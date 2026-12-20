# SPDX-License-Identifier: MIT
"""Verify hreflang declarations from saved Advertools crawls, without network access."""
from __future__ import annotations
import argparse
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit,urlunsplit,urljoin

FIELD='hreflang_nodes'
LOCALE=re.compile(r'([A-Za-z]{2})(?:-([A-Za-z]{4}))?(?:-([A-Za-z]{2}))?')


def locale(raw):
    if not isinstance(raw,str):return None
    raw=raw.strip()
    if raw.casefold()=='x-default':return 'x-default'
    m=LOCALE.fullmatch(raw)
    if not m:return None
    lang,script,region=m.groups()
    return '-'.join(filter(None,(lang.lower(),script.title() if script else None,region.upper() if region else None)))


def url(raw):
    if not isinstance(raw,str) or len(raw)>2300 or re.search(r'[\\\s\x00-\x1f\x7f]',raw) or '#' in raw:return None
    try:
        p=urlsplit(raw); host=p.hostname
        if p.scheme not in {'http','https'} or not host or p.username is not None or p.password is not None:return None
        host=f'[{host.lower()}]' if ':' in host else host.encode('idna').decode('ascii').lower()
        default=443 if p.scheme=='https' else 80
        return urlunsplit((p.scheme,host if p.port in (None,default) else f'{host}:{p.port}',p.path or '/',p.query,''))
    except (UnicodeError,ValueError):return None


class Link(HTMLParser):
    def __init__(self,node):
        super().__init__(convert_charrefs=True);self.matches=[];self.other=False;self.feed(node);self.close()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag!='link' or len(a)!=len(attrs) or 'alternate' not in (a.get('rel') or '').lower().split() or 'hreflang' not in a:self.other=True
        else:self.matches.append((a.get('hreflang'),a.get('href')))
    def handle_endtag(self,tag):self.other=True
    def handle_data(self,data):
        if data.strip():self.other=True


def load(paths):
    rows={}; any_capture=False
    for path in paths:
        with path.open('rb') as f:
            n=0
            while line:=f.readline(1_000_001):
                n+=1
                if not line.strip():continue
                try:
                    if len(line)>1_000_000:raise ValueError('line exceeds 1 MB')
                    data=json.loads(line.decode('utf-8-sig'))
                    if not isinstance(data,dict) or type(data.get('status')) is not int or not 100<=data['status']<=599:raise ValueError('expected an object with HTTP status')
                    key=url(data.get('url'))
                    if not key or key in rows or len(rows)>=10000:raise ValueError('invalid/repeated captured URL or exceeded 10,000 total pages')
                    raw=data.get(FIELD,[])
                    if isinstance(raw,str):raw=raw.split('@@') if raw else []
                    if not isinstance(raw,list) or len(raw)>50 or any(not isinstance(s,str) or not 1<=len(s)<=3000 for s in raw):raise ValueError('expected at most 50 complete alternate link tags')
                    parsed=[]
                    for node in raw:
                        scan=Link(node)
                        if scan.other or len(scan.matches)!=1:raise ValueError('invalid or split link markup; pass one complete node per entry')
                        parsed+=scan.matches
                    any_capture|=bool(raw)
                    hint=data.get('canonical'); canon=''
                    if hint:
                        if not isinstance(hint,str):raise ValueError('canonical must be a URL string')
                        try:canon=url(urljoin(key,hint)) if '@@' not in hint else None
                        except ValueError:canon=None
                    rows[key]={'status':data['status'],'canonical':canon,'tags':parsed}
                except (ValueError,TypeError) as err:raise ValueError(f'{path.name}, row {n}: {err}') from err
    if not any_capture:raise ValueError('No paired HTML tags found. Re-export with the documented hreflang_nodes selector; do not pair the two default alt_* columns.')
    return rows


def audit(rows,strict=False):
    mapped={u:{} for u in rows}; issues=[]
    def add(code,level,src,tag='',dst='',detail=''):
        issues.append({'code':code,'level':level,'source':src,'locale':tag,'target':dst,'detail':detail})
    for u,row in rows.items():
        clean=mapped[u]
        if not row['tags']:continue
        if row['status']!=200:add('source_status','blocker',u,detail=f'Declaring page has HTTP {row["status"]} in this crawl.')
        if row['canonical'] not in ('',u):add('source_canonical','blocker',u,detail='Declaring page has a different or invalid canonical URL.')
        for raw_l,raw_u in row['tags']:
            tag=locale(raw_l);dst=url(raw_u)
            if not tag:add('invalid_locale','blocker',u,raw_l or '',raw_u or '', 'Use a supported language, optional script/region, or x-default; no underscores.');continue
            if not dst:add('invalid_url','blocker',u,tag,raw_u or '', 'Use an absolute HTTP(S) URL without fragments or credentials.');continue
            targets=clean.setdefault(tag,set())
            if dst in targets:add('duplicate_declaration','warning',u,tag,dst,'This exact alternate is repeated.')
            targets.add(dst)
        if row['status']==200 and not any(u in v for v in clean.values()):add('missing_self','blocker',u,detail='The declaring page has no recognized alternate link to itself.')
        for tag,v in clean.items():
            if len(v)>1:add('conflicting_locale','blocker',u,tag,detail='The same locale points to more than one URL.')
    relations=[]
    for u,source in sorted(mapped.items()):
        source_self={k for k,v in source.items() if v=={u}}
        return_locales=source_self-{'x-default'} or source_self
        for tag,dests in sorted(source.items()):
            for v in sorted(dests):
                state='self' if u==v else 'reciprocal'; target=rows.get(v)
                if target is None:
                    state='uncaptured';add('target_uncaptured','warning',u,tag,v,'No target response in the supplied crawls; not verified.')
                elif target['status']!=200:
                    state='broken';
                    if u!=v:add('target_status','blocker',u,tag,v,f'Target has HTTP {target["status"]} in this crawl.')
                elif target['canonical'] not in ('',v):
                    state='canonical conflict';
                    if u!=v:add('target_canonical','blocker',u,tag,v,'Target canonical points elsewhere or was invalid.')
                elif u!=v:
                    target_map=mapped[v]; backs={k for k,targets in target_map.items() if targets=={u}}
                    if tag not in target_map or target_map[tag]!={v}:
                        state='locale mismatch';add('target_self_locale','blocker',u,tag,v,'The target does not declare itself with this locale.')
                    if not backs:
                        state='no return link';add('no_return_link','blocker',u,tag,v,'Target has no unambiguous alternate link back to the source.')
                    elif return_locales and not (return_locales & backs):
                        state='wrong return locale';add('return_locale_mismatch','blocker',u,tag,v,'Target returns to this URL under a different locale from the source self declaration.')
                relations.append({'source':u,'locale':tag,'target':v,'state':state})
    issues.sort(key=lambda r:(r['level'],r['source'],r['locale'],r['code'],r['target']))
    blockers=sum(x['level']=='blocker' for x in issues);warnings=len(issues)-blockers
    return {'captured_pages':len(rows),'declaring_pages':sum(bool(r['tags']) for r in rows.values()),'relations':relations,'issues':issues,'blockers':blockers,'warnings':warnings,'passed':not (blockers or (strict and warnings))}


def counts(num,unit):return f'{num} {unit}' + ('s' if num!=1 else '')


def render(r,limit):
    e=lambda s:escape(str(s),quote=True)
    items=''.join('<tr>'+''.join(f'<td>{e(x[k])}</td>' for k in ('level','source','locale','target','detail'))+'</tr>' for x in r['issues'][:limit]) or '<tr><td colspan="5">No issues in the supplied capture.</td></tr>'
    pairs=''.join('<tr>'+''.join(f'<td>{e(x[k])}</td>' for k in ('source','locale','target','state'))+'</tr>' for x in r['relations'][:limit]) or '<tr><td colspan="4">No valid declarations.</td></tr>'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SEO Hreflang Matrix</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#111d2d;color:#f4f7ff;font:16px/1.5 system-ui}}main{{max-width:1120px;margin:auto;padding:1.55rem 1rem}}h1{{font-size:clamp(2rem,5vw,3.3rem);margin:.25rem 0}}h2{{margin:1rem 0 .35rem}}p{{color:#c4d5e8}}.tag,strong{{color:#a7eee1}}.stats{{display:flex;flex-wrap:wrap;gap:.55rem}}.stats b,.wrap{{border:1px solid #47617b;background:#1c3049;border-radius:.6rem;padding:.55rem .7rem}}.wrap{{overflow:auto;padding:0}}table{{width:100%;min-width:730px;border-collapse:collapse;text-align:left}}td,th{{padding:.52rem .65rem;border-bottom:1px solid #41607b;overflow-wrap:anywhere}}th{{background:#263f5c;white-space:nowrap}}td:first-child{{width:14%}}.rel td:first-child{{width:32%}}small{{color:#c4d5e8}}
</style></head><body><main><div class="tag">Advertools extension · Offline crawl audit</div><h1>SEO Hreflang Matrix</h1><div class="stats"><b>{'PASS' if r['passed'] else 'BLOCKED'}</b><b>{r['captured_pages']} captured pages</b><b>{r['declaring_pages']} declaring pages</b><b>{counts(r['blockers'],'blocker')}</b><b>{counts(r['warnings'],'warning')}</b></div><p>Inspect reciprocal language links and self declarations. An uncaptured target is not a verified broken URL.</p><h2>Review worklist</h2><small>Showing {min(len(r['issues']),limit)} of {len(r['issues'])} findings.</small><div class="wrap" role="region" aria-label="Review worklist" tabindex="0"><table><thead><tr><th>Level</th><th>Source URL</th><th>Locale</th><th>Target URL</th><th>Finding</th></tr></thead><tbody>{items}</tbody></table></div><h2>Locale matrix</h2><small>Showing {min(len(r['relations']),limit)} of {len(r['relations'])} declarations. Full export in JSON.</small><div class="wrap" role="region" aria-label="Locale matrix" tabindex="0"><table class="rel"><thead><tr><th>Source URL</th><th>Locale</th><th>Target URL</th><th>State</th></tr></thead><tbody>{pairs}</tbody></table></div><p>HTML declarations in the supplied crawl only. Does not make site changes or guarantee Google indexing.</p></main></body></html>'''


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('crawls',nargs='+',type=Path);p.add_argument('--html',type=Path);p.add_argument('--json',type=Path);p.add_argument('--limit',type=int,default=50);p.add_argument('--strict',action='store_true');a=p.parse_args(argv)
    if not 1<=a.limit<=200 or len(a.crawls)>20:p.error('Pass 1–20 crawls and an HTML row limit of 1–200.')
    try:
        paths=[x.resolve() for x in (*a.crawls,a.html,a.json) if x]
        if len(set(paths))!=len(paths):raise ValueError('Input and report paths must be distinct.')
        r=audit(load(a.crawls),a.strict)
        if a.json:a.json.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        if a.html:a.html.write_text(render(r,a.limit),encoding='utf-8')
        print(f"{'PASS' if r['passed'] else 'BLOCKED'} | {r['captured_pages']} pages | {len(r['relations'])} declarations | {counts(r['blockers'],'blocker')} | {counts(r['warnings'],'warning')}")
        return 0 if r['passed'] else 1
    except (OSError,ValueError) as e:p.exit(2,f'Input or report error: {e}\n')

if __name__=='__main__':raise SystemExit(main())
