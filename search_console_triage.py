# SPDX-License-Identifier: MIT
"""Compare two same-scope English Search Console performance CSVs offline."""
from __future__ import annotations
import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html import escape
import json
from pathlib import Path
import re

DIMENSIONS = {'top queries':'query','queries':'query','query':'query','top pages':'page','pages':'page','page':'page'}
NUMBER = re.compile(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)')
MAX_ROWS = 100_000


@dataclass(frozen=True)
class Metric:
    clicks: int
    impressions: int
    position: Decimal

    @property
    def ctr(self):
        return self.clicks / self.impressions if self.impressions else None


def integer(raw):
    if not NUMBER.fullmatch(raw) or len(raw)>18:
        raise ValueError('counts must be whole, nonnegative numbers')
    return int(raw.replace(',', ''))


def read_export(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        table = csv.reader(f)
        names = [field.strip().casefold() for field in next(table, [])]
        if len(set(names)) != len(names):
            raise ValueError(f'{path}: repeated column names')
        keys = [field for field in names if field in DIMENSIONS]
        required = ('clicks','impressions','position')
        if len(keys)!=1 or any(field not in names for field in required):
            raise ValueError(f'{path}: expected one Queries or Pages dimension plus Clicks, Impressions and Position')
        indexes = [names.index(field) for field in (keys[0], *required)]
        records = {}
        for row in table:
            line = table.line_num
            if not row or not any(field.strip() for field in row):
                continue
            try:
                if len(records)>=MAX_ROWS:
                    raise ValueError(f'maximum {MAX_ROWS:,} rows')
                if len(row)!=len(names):
                    raise ValueError('CSV fields do not match header')
                key, clicks, impressions, position = (row[n].strip() for n in indexes)
                if not key or len(key)>2400 or key in records:
                    raise ValueError('key is empty, too long or duplicated (use one dimension and one scope)')
                c, i = integer(clicks),integer(impressions)
                p = Decimal(position or '0')
                if c>i or not p.is_finite() or p<0 or p>Decimal('1000000') or (i and p<1):
                    raise ValueError('inconsistent clicks, impressions or position')
                records[key]=Metric(c,i,p)
            except (ValueError,InvalidOperation) as err:
                raise ValueError(f'{path}, row {line}: {err}') from err
        if not records:
            raise ValueError(f'{path}: export has no usable rows')
        return DIMENSIONS[keys[0]], records


def rollup(rows):
    c = sum(x.clicks for x in rows)
    i = sum(x.impressions for x in rows)
    return {'clicks':c, 'impressions':i, 'ctr_pct':round(100*c/i,4) if i else None}


def compare(earlier, latest, dimension, *, minimum=200, click_floor=5, ctr_floor=.5):
    items=[]
    for key in sorted(earlier.keys() & latest.keys()):
        a,b=earlier[key],latest[key]
        change=b.clicks-a.clicks
        ctr_change = None if a.ctr is None or b.ctr is None else 100*(b.ctr-a.ctr)
        position_change = float(b.position-a.position) if a.impressions and b.impressions else None
        signal, action, exposure, response = 'Monitor','Watch the next equivalent reporting period.',None,None
        if min(a.impressions,b.impressions)<minimum:
            signal,action='Low volume','Wait for more impressions before attributing the change.'
        elif a.ctr is not None and b.ctr is not None:
            # Symmetric two-factor arithmetic: the two terms add to the observed click delta.
            exposure=(b.impressions-a.impressions)*(a.ctr+b.ctr)/2
            response=(b.ctr-a.ctr)*(a.impressions+b.impressions)/2
            if change<=-click_floor:
                if exposure<0 and abs(exposure)>abs(response):
                    signal,action='Visibility loss','Inspect indexing, coverage, and relevant search demand.'
                elif response<0:
                    signal,action='CTR loss','Review search intent, competing results, title and snippet.'
                else:
                    signal,action='Click loss','Check both exposure and CTR before changing the page.'
            elif ctr_change <= -ctr_floor and b.impressions>=a.impressions:
                signal,action='CTR watch','More impressions may be masking weaker CTR. Review the result snippet.'
            elif change>=click_floor:
                signal,action='Gain','Check what changed and whether the gain persists.'
        items.append({'key':key,'signal':signal,'next_check':action,'previous_clicks':a.clicks,'current_clicks':b.clicks,
                      'click_delta':change,'previous_impressions':a.impressions,'current_impressions':b.impressions,
                      'ctr_delta_pp':round(ctr_change,4) if ctr_change is not None else None,
                      'position_delta':position_change,'impression_component':round(exposure,4) if exposure is not None else None,
                      'ctr_component':round(response,4) if response is not None else None})
    order={'Visibility loss':0,'CTR loss':0,'Click loss':0,'CTR watch':1,'Gain':2,'Monitor':3,'Low volume':4}
    items.sort(key=lambda row:(order[row['signal']],row['click_delta'], -row['current_impressions'],row['key']))
    overlap=earlier.keys() & latest.keys()
    return {'dimension':dimension,'minimum_impressions_each':minimum,'min_click_loss':click_floor,'ctr_watch_pp':ctr_floor,
            'previous_matched':rollup([earlier[k] for k in overlap]),'current_matched':rollup([latest[k] for k in overlap]),
            'matched_count':len(overlap),'prior_only':sorted(earlier.keys()-overlap),'current_only':sorted(latest.keys()-overlap),'findings':items}


def render(data, label_a, label_b, limit):
    esc=lambda s:escape(str(s),quote=True)
    a,b=data['previous_matched'],data['current_matched']
    pct=lambda x:'n/a' if x is None else f'{x:.2f}%'
    signed=lambda x:'n/a' if x is None else f'{x:+.2f}'
    focus=[r for r in data['findings'] if r['signal'] in {'Visibility loss','CTR loss','Click loss','CTR watch'}]
    table=[]
    for r in data['findings'][:limit]:
        table.append(f"<tr><td>{esc(r['key'])}</td><td><b>{esc(r['signal'])}</b></td><td>{r['click_delta']:+,}</td><td>{signed(r['ctr_delta_pp'])}</td><td>{signed(r['position_delta'])}</td><td>{esc(r['next_check'])}</td></tr>")
    if not table:
        table=['<tr><td colspan="6">No matching keys. Check that the reports use the same scope.</td></tr>']
    coverage=[]
    for title,rows in [('Only in earlier export',data['prior_only']),('Only in recent export',data['current_only'])]:
        coverage.append(f'<div><strong>{len(rows)}</strong> {title}<ul>'+(''.join(f'<li>{esc(k)}</li>' for k in rows[:8]) or '<li>None</li>')+'</ul></div>')
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Search Console Opportunity Triage</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#101928;color:#edf6fc;font:1rem/1.55 system-ui}}main{{max-width:1130px;margin:auto;padding:2.1rem 1rem}}h1{{font-size:clamp(2rem,5vw,3rem);line-height:1.12;margin:.32rem 0}}h2{{margin:.9rem 0 .35rem}}.eyebrow{{font-size:.8rem;text-transform:uppercase;letter-spacing:.12em;color:#9aebd7}}p{{color:#c7d8e9}}.cards,.coverage{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:.65rem}}.cards div,.coverage div{{padding:.65rem .8rem;border:1px solid #3a5066;background:#1a2c40;border-radius:.65rem;overflow-wrap:anywhere}}.cards strong{{display:block;color:#9aebd7;font-size:1.38rem}}.coverage strong{{color:#9aebd7}}.scroll{{overflow:auto;border:1px solid #3a5066;border-radius:.65rem}}table{{border-spacing:0;min-width:800px;width:100%;text-align:left;table-layout:fixed}}th:nth-child(1){{width:26%}}th:nth-child(2){{width:14%}}th:nth-child(3){{width:9%}}th:nth-child(4){{width:11%}}th:nth-child(5){{width:12%}}td,th{{padding:.57rem .6rem;border-bottom:1px solid #3a5066;overflow-wrap:anywhere}}th{{background:#263e54;overflow-wrap:normal}}td:first-child{{max-width:300px}}tr:nth-child(even){{background:#162735}}b{{color:#a8edde}}ul{{margin:.25rem 0;padding-left:1.24rem}}footer{{margin-top:1rem;color:#bed1e3}}@media(max-width:600px){{.cards{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
</style></head><body><main><div class="eyebrow">Advertools extension · Offline SEO analysis</div><h1>Search Console Opportunity Triage</h1><p>Matched {esc(data['dimension'])} rows · {esc(label_a)} to {esc(label_b)}. Unmatched rows are not assumed to have zero clicks.</p><div class="cards"><div><strong>{data['matched_count']}</strong>Matched rows</div><div><strong>{a['clicks']:,} → {b['clicks']:,}</strong>Matched clicks</div><div><strong>{pct(a['ctr_pct'])} → {pct(b['ctr_pct'])}</strong>Matched impression-weighted CTR</div><div><strong>{len(focus)}</strong>Priorities to inspect</div></div><h2>Opportunity shortlist</h2><p>Showing up to {limit} matched rows. CTR changes are percentage points; a positive position change is a worse average position. Scroll the table sideways if needed.</p><div class="scroll" role="region" tabindex="0" aria-label="Opportunity shortlist"><table><thead><tr><th>Matched item</th><th>Signal</th><th>Clicks Δ</th><th>CTR Δ (pp)</th><th>Position Δ</th><th>Suggested check</th></tr></thead><tbody>{''.join(table)}</tbody></table></div><h2>Export coverage</h2><div class="coverage">{''.join(coverage)}</div><footer>Flags are review suggestions, not causal findings or traffic forecasts. Export coverage can differ because rows are limited or omitted. Compare equal-length periods with the same property, search type, dimensions and filters.</footer></main></body></html>'''


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('earlier',type=Path);p.add_argument('recent',type=Path)
    p.add_argument('--earlier-label',default='Earlier period');p.add_argument('--recent-label',default='Recent period')
    p.add_argument('--min-impressions',type=int,default=200);p.add_argument('--min-click-loss',type=int,default=5)
    p.add_argument('--ctr-watch-pp',type=float,default=.5);p.add_argument('--limit',type=int,default=20)
    p.add_argument('--json',type=Path,dest='json_output');p.add_argument('--html',type=Path)
    a=p.parse_args(argv)
    if min(a.min_impressions,a.min_click_loss,a.limit)<1 or not 0<a.ctr_watch_pp<=100 or a.limit>1000:
        p.error('Minimums must be positive; CTR threshold may be up to 100 pp; limit may be up to 1,000.')
    try:
        paths=(a.earlier.resolve(),a.recent.resolve())
        out=[x.resolve() for x in (a.json_output,a.html) if x is not None]
        if any(x in paths for x in out) or len(set(out))!=len(out):
            raise ValueError('Report outputs must use separate paths and cannot overwrite either input CSV.')
        d,x=read_export(a.earlier);e,y=read_export(a.recent)
        if d!=e: raise ValueError('Mismatched export dimensions: compare Queries with Queries or Pages with Pages.')
        report=compare(x,y,d,minimum=a.min_impressions,click_floor=a.min_click_loss,ctr_floor=a.ctr_watch_pp)
        report.update(earlier_label=a.earlier_label,recent_label=a.recent_label)
        if a.json_output: a.json_output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        if a.html: a.html.write_text(render(report,a.earlier_label,a.recent_label,a.limit),encoding='utf8')
        print(f"{d}: {report['matched_count']} matched, {len(report['prior_only'])} earlier-only, {len(report['current_only'])} recent-only")
        return 0
    except (OSError,ValueError,csv.Error) as err:
        p.exit(2,f'Input or report error: {err}\n')


if __name__=='__main__':
    raise SystemExit(main())
