# SPDX-License-Identifier: MIT
"""Review a migration URL map against saved Advertools redirect observations."""
import argparse,csv,json,re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit

CODES={'301','302','303','307','308','meta refresh'}


def normalize(s):
    if not isinstance(s,str) or not s or len(s)>2300 or re.search(r'[\s\\#\x00-\x1f\x7f]',s):raise ValueError('Expected an absolute HTTP(S) URL without spaces or fragments.')
    p=urlsplit(s)
    if p.scheme not in ('http','https') or not p.hostname or p.username is not None or p.password is not None:raise ValueError('Expected an absolute HTTP(S) URL without credentials.')
    h=p.hostname.lower();host=f'[{h}]' if ':' in h else h.encode('idna').decode('ascii')
    port=p.port
    if port is not None and port!=(80 if p.scheme=='http' else 443):host+=f':{port}'
    return urlunsplit((p.scheme,host,p.path or '/',p.query,''))


def expected(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        tab=csv.reader(f,strict=True);rows={}
        if next(tab,[])!=['source','expected']:raise ValueError('CSV columns must be source,expected.')
        for i,row in enumerate(tab,2):
            if len(row)!=2 or len(rows)>=2000:raise ValueError(f'Map row {i}: expected two fields, at most 2,000 map entries.')
            a,b=(normalize(s.strip()) for s in row)
            if a in rows:raise ValueError(f'Map row {i}: repeated source.')
            rows[a]=b
        if not rows:raise ValueError('Empty redirect map.')
        return rows


def sequence(x):
    if x is None or x=='':return []
    if isinstance(x,str):return x.split('@@')
    if isinstance(x,list):return x
    raise ValueError('Expected a list or delimiter-joined redirect field.')


def captures(path):
    rows={}
    with path.open('rb') as f:
        n=0
        while line:=f.readline(1_000_001):
            n+=1
            if n>30000 or len(line)>1_000_000:raise ValueError('Capture exceeds 30,000 lines or 1 MB per line.')
            if not line.strip():continue
            try:
                row=json.loads(line.decode('utf-8-sig'))
                if not isinstance(row,dict):raise ValueError('Expected a capture object.')
                landed=normalize(row.get('url'));trail=[normalize(x) for x in sequence(row.get('redirect_urls'))];steps=trail+[landed]
                status=row.get('status');err=row.get('errors');raw=sequence(row.get('redirect_reasons'))
                reasons=[str(x).casefold() for x in raw]
                if len(trail)>40 or (status is not None and (type(status) is not int or not 100<=status<=599)) or (status is None and not isinstance(err,str)):raise ValueError('Expected a captured HTTP status or a crawler error and no more than 40 hops.')
                if row.get('redirect_times',len(trail))!=len(trail) or (reasons and (len(reasons)!=len(trail) or any(x not in CODES for x in reasons))):raise ValueError('Redirect count and reasons do not agree with the captured path.')
                entry={'path':steps,'status':status,'error':bool(err),'reasons':reasons};entries=rows.setdefault(steps[0],[])
                if entry not in entries:
                    if len(entries)>=25:raise ValueError('Too many distinct observations for one source.')
                    entries.append(entry)
            except (ValueError,RecursionError) as e:raise ValueError(f'Capture row {n}: {e}') from e
    return rows


def audit(targets,seen,hop_limit=1,strict=False):
    rows=[]
    for source,dest in targets.items():
        entries=seen.get(source,[]);issues=[]
        def flag(code,level,desc):issues.append({'code':code,'level':level,'detail':desc})
        if not entries:flag('uncaptured','unknown','No observation for this starting URL.')
        elif len(entries)>1:flag('conflict','unknown','Multiple distinct observations for the same starting URL; review separately.')
        else:
            entry=entries[0];trail=entry['path'];terminal=entry['status'];hops=len(trail)-1
            if len(set(trail))!=len(trail):flag('repeat','blocker','A URL repeats within the captured path. Review for a loop.')
            if hops>hop_limit:flag('chain','warning',f'{hops} captured redirects; preferred maximum {hop_limit}.')
            if any(r not in ('301','308') for r in entry['reasons']):flag('not_permanent','warning','The path contains a temporary or client-side redirect.')
            if hops and not entry['reasons']:flag('unknown_reasons','unknown','Redirect response types were not captured.')
            if terminal is None or entry['error']:flag('crawl_error','unknown','The crawler did not verify a completed response.')
            else:
                if terminal!=200:flag('status','blocker',f'Observed landing response was HTTP {terminal}, not 200.')
                if trail[-1]!=dest:flag('target','blocker','Observed landing URL differs from the expected destination.')
        rows.append({'source':source,'expected':dest,'observations':entries,'issues':issues})
    totals={k:sum(q['level']==k for row in rows for q in row['issues']) for k in ('blocker','warning','unknown')}
    return {'rows':rows,'counts':totals,'passed':not (totals['blocker'] or (strict and (totals['warning'] or totals['unknown']))),'verified_clean':sum(not r['issues'] for r in rows)}


def render(data):
    esc=lambda x:escape(str(x),quote=True)
    cards=[]
    for r in data['rows'][:100]:
        evidence=[]
        for ob in r['observations'][:3]:
            evidence.append('<p>Observed: <code>'+esc(' → '.join(ob['path']))+'</code> · '+(f'HTTP {ob["status"]}' if ob['status'] is not None else 'No completed response')+'</p>')
        issues=''.join(f'<li class="{q["level"]}">{esc(q["detail"])}</li>' for q in r['issues']) or '<li>Expected landing verified.</li>'
        cards.append(f'<article><h2>{esc(r["source"])}</h2><p>Expected: <code>{esc(r["expected"])}</code></p>{"".join(evidence)}<ul>{issues}</ul></article>')
    c=data['counts'];headline='BLOCKED' if not data['passed'] else 'REVIEW' if c['unknown'] or c['warning'] else 'PASS'
    label=lambda n,s:f'{n} {s}'+('s' if n!=1 else '')
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SEO Redirect Migration Map</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#111d31;color:#f0f6ff;font:16px/1.5 system-ui}}main{{max-width:1010px;margin:auto;padding:1.6rem 1rem}}h1{{font-size:clamp(2rem,5vw,3.3rem);line-height:1.12;margin:.4rem 0}}h2{{font-size:1.13rem;margin:0;overflow-wrap:anywhere}}p{{color:#c7d9eb;margin:.3rem 0}}code{{overflow-wrap:anywhere}}.tag{{color:#a0eedd}}.stats{{display:flex;flex-wrap:wrap;gap:.5rem;margin:.9rem 0}}.stats b,article{{background:#1b3049;border:1px solid #446582;border-radius:.6rem;padding:.55rem .8rem}}article{{margin:.6rem 0}}ul{{margin:.25rem 0;padding-left:1.2rem}}.blocker{{color:#ffc5d3}}.warning,.unknown{{color:#ffe29c}}</style></head><body><main><div class="tag">Advertools extension · Offline redirect verification</div><h1>SEO Redirect Migration Map</h1><div class="stats"><b>{headline}</b><b>{data['verified_clean']}/{len(data['rows'])} verified clean</b><b>{label(c['blocker'],'blocker')}</b><b>{label(c['warning'],'warning')}</b><b>{label(c['unknown'],'unknown')}</b></div><p>Showing {min(100,len(data['rows']))} routes and up to three observations per route. Full details in JSON. Uncaptured does not mean broken.</p>{''.join(cards)}<p>This report describes the supplied capture. No live requests or changes were made.</p></main></body></html>'''


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('map',type=Path);p.add_argument('crawl',type=Path);p.add_argument('--max-hops',type=int,default=1);p.add_argument('--strict',action='store_true');p.add_argument('--html',type=Path);p.add_argument('--json',type=Path);a=p.parse_args(argv)
    if not 0<=a.max_hops<=20:p.error('Choose a maximum of 0–20 hops.')
    try:
        paths=[x.resolve() for x in (a.map,a.crawl,a.html,a.json) if x]
        if len(set(paths))!=len(paths):raise ValueError('Use distinct input and output paths.')
        r=audit(expected(a.map),captures(a.crawl),a.max_hops,a.strict)
        if a.html:a.html.write_text(render(r),encoding='utf-8')
        if a.json:a.json.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f"{'PASS' if r['passed'] else 'BLOCKED'} | {r['verified_clean']}/{len(r['rows'])} verified clean | {r['counts']}")
        return 0 if r['passed'] else 1
    except (OSError,ValueError,csv.Error) as e:p.exit(2,f'Input or report error: {e}\n')

if __name__=='__main__':raise SystemExit(main())
