# SPDX-License-Identifier: MIT
"""Build an evidence-based internal-link worklist from a saved Advertools crawl."""
from __future__ import annotations
import argparse
from collections import defaultdict, deque
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

STOP=set('a an and as at by for from in is it of on or so the to up your our home page site how what with this that'.split())
MAX_LINE=2_000_000


def site(url):
    p=urlsplit(url)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password:
        raise ValueError('Expected an absolute http or https URL without credentials.')
    port=p.port or (443 if p.scheme=='https' else 80)
    return p.scheme,p.hostname.casefold(),port


def normal(value, base=None):
    if not isinstance(value,str) or not value.strip() or len(value)>3000: return None
    try:
        p=urlsplit(urljoin(base,value.strip()) if base else value.strip()); scheme,host,port=site(p.geturl())
        host=f'[{host}]' if ':' in host else host
        netloc=host if port==(443 if scheme=='https' else 80) else f'{host}:{port}'
        return urlunsplit((scheme,netloc,p.path or '/',p.query,''))
    except ValueError:return None


def seq(value):
    if isinstance(value,str):return value.split('@@') if value else []
    if isinstance(value,list):return value
    return []


def directive(row):
    raw=[]
    for name,value in row.items():
        lower=name.casefold().replace('_','-')
        if lower in {'meta-robots','meta-googlebot','robots','resp-headers-x-robots-tag','x-robots-tag'}:
            raw.extend(str(cell).casefold() for cell in seq(value))
    return set(re.findall('[a-z]+',' '.join(raw)))


def read_crawl(path,origin):
    pages={}; ignored=0
    with Path(path).open('rb') as f:
        number=0
        while line:=f.readline(MAX_LINE+1):
            number+=1
            if len(line)>MAX_LINE:raise ValueError(f'Row {number} exceeds 2 MB.')
            if not line.strip():continue
            try:
                x=json.loads(line.decode('utf-8-sig'))
                if not isinstance(x,dict) or type(x.get('status')) is not int:raise ValueError('expected an Advertools row with integer status')
                u=normal(x.get('url'))
                if not u:raise ValueError('missing or invalid response URL')
                if site(u)!=origin:ignored+=1;continue
                if u in pages or len(pages)>=10_000:raise ValueError('duplicate response URL or crawl exceeds 10,000 unique pages')
                flags=directive(x); candidates=seq(x.get('canonical'))
                canonical=all(normal(c,u)==u for c in candidates)
                fields={k.casefold().replace('_','-'):v for k,v in x.items()}
                raw_type=fields.get('resp-headers-content-type',fields.get('content-type',''))
                content=raw_type.partition(';')[0].strip().casefold() if isinstance(raw_type,str) else ''
                eligible=x['status']==200 and not ({'noindex','none'}&flags) and canonical and content in ('','text/html','application/xhtml+xml')
                raw_links=seq(x.get('links_url')); nofollows=seq(x.get('links_nofollow'))
                flags_present='links_nofollow' in x and x['links_nofollow'] not in (None,'')
                if flags_present and (len(raw_links)!=len(nofollows) or any(str(v).lower() not in ('true','false','1','0') for v in nofollows)):
                    raise ValueError('invalid or misaligned per-link nofollow values')
                if not flags_present:nofollows=['False']*len(raw_links)
                links=set(); observed=set()
                source_ok=eligible and not ({'nofollow','none'} & flags)
                if source_ok:
                    for dest,block in zip(raw_links,nofollows):
                        target=normal(dest,u)
                        if target and target!=u and site(target)==origin:
                            observed.add(target)
                            if str(block).casefold() not in ('true','1'):links.add(target)
                title=str(x.get('title') or x.get('h1') or '')[:300]
                words=' '.join([title,str(x.get('h1') or '')[:500],unquote(urlsplit(u).path.replace('-',' ').replace('_',' '))])
                tokens={t for t in re.findall(r'[^\W\d_]{3,}',words.casefold())[:80] if t not in STOP}
                pages[u]={'eligible':eligible,'title':title,'tokens':tokens,'links':links,'observed':observed,'source_ok':source_ok,'status':x['status']}
            except (ValueError,TypeError,UnicodeError) as e:raise ValueError(f'Invalid crawl row {number}: {e}') from e
    return pages,ignored


def plan(pages,entry,sources_per_target=3,max_targets=100,underlinked=1):
    eligible={u:p for u,p in pages.items() if p['eligible']}
    if entry not in eligible:raise ValueError('Entry URL must be an eligible 200 HTML page in the saved crawl.')
    incoming=defaultdict(set)
    for u,p in eligible.items():
        for dest in p['links'] & eligible.keys():incoming[dest].add(u)
    depth={entry:0};queue=deque([entry])
    while queue:
        u=queue.popleft()
        for dest in sorted(eligible[u]['links'] & eligible.keys() - depth.keys()):
            depth[dest]=depth[u]+1;queue.append(dest)
    bucket=defaultdict(list)
    for u in sorted(depth,key=lambda v:(depth[v],v)):
        if eligible[u]['source_ok']:
            for word in eligible[u]['tokens']:bucket[word].append(u)
    def level(u):
        if not incoming[u]:return 'No inbound links'
        if u not in depth:return 'Unreachable from entry'
        if len(incoming[u])<=underlinked:return 'Underlinked'
        return None
    targets=[u for u in eligible if u!=entry and level(u)]
    rank={'No inbound links':0,'Unreachable from entry':1,'Underlinked':2}
    targets.sort(key=lambda u:(rank[level(u)],len(incoming[u]),-(depth.get(u,0)),u))
    findings=[]
    for u in targets[:max_targets]:
        target=eligible[u]; matches=set()
        for word in target['tokens']:matches.update(bucket[word][:80])
        candidates=[]
        top_section=lambda s: urlsplit(s).path.strip('/').split('/')[0]
        for source in matches:
            if source==u or u in eligible[source]['observed']:continue
            words=target['tokens']&eligible[source]['tokens']
            if not words:continue
            score=sum(1/len(bucket[w])**.5 for w in words)*3
            if top_section(source) and top_section(source)==top_section(u):score+=.4
            score+=.3/(depth[source]+1)
            candidates.append({'from':source,'from_title':eligible[source]['title'],'depth':depth[source],'terms':sorted(words),'score':round(score,4)})
        candidates.sort(key=lambda r:(-r['score'],r['depth'],r['from']))
        findings.append({'url':u,'title':target['title'],'state':level(u),'inbound_count':len(incoming[u]),'depth':depth.get(u),'candidates':candidates[:sources_per_target]})
    return {'entry':entry,'eligible_count':len(eligible),'reachable_count':len(depth),'excluded_count':len(pages)-len(eligible),'orphan_count':sum(not incoming[u] for u in eligible if u!=entry),'unreachable_count':len(eligible)-len(depth),'findings_total':len(targets),'findings':findings}


def render(r):
    e=lambda value:escape(str(value),quote=True)
    cards=[]
    for f in r['findings']:
        items=''.join(f"<li><strong>{e(c['from_title'] or c['from'])}</strong><br><code>{e(c['from'])}</code><br>Shared terms: {e(', '.join(c['terms']))} · source depth {c['depth']}</li>" for c in f['candidates']) or '<li>No relevant reachable source in this capture. Review manually.</li>'
        cards.append(f"<article><p class='badge'>{e(f['state'])} · {f['inbound_count']} inbound · entry depth {e(f['depth'] if f['depth'] is not None else 'unreachable')}</p><h2>{e(f['title'] or f['url'])}</h2><p><code>{e(f['url'])}</code></p><h3>Review these source pages</h3><ul>{items}</ul></article>")
    if not cards:cards=['<article><h2>No opportunities at this threshold</h2><p>All eligible non-entry pages were reachable and above the configured inbound-link threshold.</p></article>']
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Internal Link Planner</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#111b2b;color:#f2f7fd;font:1rem/1.52 system-ui}}main{{max-width:1050px;margin:auto;padding:1.8rem 1rem}}h1{{font-size:clamp(2rem,5vw,3.15rem);margin:.35rem 0}}h2,h3{{margin:.35rem 0}}h3{{font-size:1rem}}p{{color:#c7d8ea;margin:.4rem 0}}.badge,strong{{color:#a8eedc}}.badge{{font-size:.86rem;font-weight:700}}code{{overflow-wrap:anywhere}}article,.stats div{{border:1px solid #415973;background:#1a2b40;border-radius:.7rem;padding:.65rem .9rem}}article{{margin:.65rem 0}}ul{{padding-left:1.3rem;margin:.3rem 0}}li+li{{margin-top:.3rem}}.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:.55rem;margin:1rem 0}}.stats strong{{display:block;font-size:1.35rem}}footer{{color:#c7d8ea;margin-top:.9rem}}
</style></head><body><main><div class="badge">Advertools extension · Offline crawl analysis</div><h1>Internal Link Planner</h1><p>Entry <code>{e(r['entry'])}</code>. Recommendations are for review; no site edits are made.</p><div class="stats"><div><strong>{r['eligible_count']}</strong>Eligible pages</div><div><strong>{r['reachable_count']}</strong>Reachable from entry</div><div><strong>{r['orphan_count']}</strong>No captured inbound</div><div><strong>{r['unreachable_count']}</strong>Unreachable from entry</div></div><p>{len(r['findings'])} of {r['findings_total']} opportunities shown · {r['excluded_count']} same-origin crawl rows excluded as non-eligible.</p>{''.join(cards)}<footer>Counts apply only to the supplied crawl. Missing links or pages in a limited capture do not prove that a page is orphaned on the live site. Review each recommendation in context.</footer></main></body></html>'''


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('crawl',type=Path);p.add_argument('--entry',required=True);p.add_argument('--json',type=Path,dest='json_output');p.add_argument('--html',type=Path)
    p.add_argument('--underlinked',type=int,default=1);p.add_argument('--per-target',type=int,default=3);p.add_argument('--limit',type=int,default=100);a=p.parse_args(argv)
    if not 0<=a.underlinked<=25 or not 1<=a.per_target<=10 or not 1<=a.limit<=200:p.error('Invalid report limit.')
    try:
        entry=normal(a.entry)
        if not entry: raise ValueError('Give an absolute entry URL.')
        outs=[x.resolve() for x in (a.json_output,a.html) if x]
        if a.crawl.resolve() in outs or len(set(outs))!=len(outs):raise ValueError('Report paths must differ from each other and the input crawl.')
        pages,ignored=read_crawl(a.crawl,site(entry));r=plan(pages,entry,a.per_target,a.limit,a.underlinked);r['off_origin_ignored']=ignored
        if a.json_output:a.json_output.write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
        if a.html:a.html.write_text(render(r),encoding='utf8')
        print(f"{r['eligible_count']} eligible | {r['reachable_count']} reachable | {r['orphan_count']} no captured inbound | {r['findings_total']} opportunities")
        return 0
    except (OSError,ValueError,TypeError) as error:p.exit(2,f'Input or report error: {error}\n')


if __name__=='__main__':raise SystemExit(main())
