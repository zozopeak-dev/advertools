# SPDX-License-Identifier: MIT
"""Reconcile saved Advertools sitemap memberships and crawl outcomes, offline."""
import argparse
from collections import Counter, defaultdict
import csv
from html import escape
import json
from pathlib import Path
from urllib.parse import urlsplit


def split_url(value):
    if not isinstance(value,str) or not value or any(c.isspace() or ord(c)<32 or c=='\\' for c in value):
        raise ValueError('expected an absolute HTTP(S) URL')
    a=urlsplit(value)
    if a.scheme not in ('http','https') or not a.hostname or a.username is not None or '#' in value:
        raise ValueError('expected an HTTP(S) URL without credentials or a fragment')
    _=a.port
    return a


def origin(value):
    a=split_url(value)
    port=a.port if a.port is not None else (443 if a.scheme=='https' else 80)
    return a.scheme,a.hostname,port


def scope(value):
    a=split_url(value)
    if a.path not in ('','/') or '?' in value:raise argparse.ArgumentTypeError('Origin must not contain a path or query')
    return origin(value)


def membership(path):
    entries=defaultdict(Counter)
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or not {'loc','sitemap'}<=set(reader.fieldnames):raise ValueError('Sitemap CSV needs loc and sitemap columns')
        if len(reader.fieldnames)!=len(set(reader.fieldnames)):raise ValueError('Sitemap CSV has repeated headings')
        for row in reader:
            try:
                if None in row or None in row.values():raise ValueError('Malformed CSV row')
                if row.get('errors'):raise ValueError('Sitemap export includes an error; use a complete snapshot')
                u,s=row['loc'],row['sitemap'];split_url(u);split_url(s)
                entries[u][s]+=1
            except ValueError as ex:raise ValueError(f'Sitemap CSV line {reader.line_num}: {ex}') from ex
    if not entries:raise ValueError('No sitemap entries found')
    return entries


def observations(path):
    found=defaultdict(set)
    with path.open(encoding='utf-8-sig') as f:
        for n,line in enumerate(f,1):
            if not line.strip():continue
            try:
                row=json.loads(line)
                if not isinstance(row,dict):raise ValueError('Expected an object')
                u=row.get('url');split_url(u)
                status=row.get('status');chain=row.get('redirect_urls')
                if chain is None:chain=''
                if not isinstance(chain,str):raise ValueError('redirect_urls must be an Advertools @@-joined string')
                sources=chain.split('@@') if chain else []
                if status is None and row.get('errors') and not chain:
                    found[u].add((None,None));continue
                if type(status) is not int or not 100<=status<=599:raise ValueError('Expected an integer HTTP status or crawl error')
                for src in sources:split_url(src)
                if len(set(sources+[u]))!=len(sources)+1:raise ValueError('Redirect trace repeats a URL')
                found[u].add((u,status))
                for src in sources:found[src].add((u,status))
            except ValueError as ex:raise ValueError(f'Crawl JSONL line {n}: {ex}') from ex
    if not found:raise ValueError('No crawl observations found')
    return found


def reconcile(entries,seen,origins):
    rows=[];stats=Counter();groups=defaultdict(Counter);active=0
    def state(u):
        obs=seen.get(u,set())
        if not obs:return 'not observed','No saved observation; not evidence of deletion'
        if len(obs)>1:return 'conflicting observations', ' | '.join(f'{dest or "no response"} ({status if status else "error"})' for dest,status in sorted(obs,key=lambda t:(t[0] or '',t[1] or 0)))
        dest,status=next(iter(obs))
        if dest is None:return 'crawl error','No recorded HTTP response'
        if dest!=u:return 'redirected',f'{dest} (final HTTP {status})'
        if status==200:return 'healthy','Direct HTTP 200'
        if status in (404,410):return 'stale',f'Direct HTTP {status}'
        if 300<=status<400:return 'redirect unresolved',f'Direct HTTP {status}; final target not captured'
        return 'non-200',f'Direct HTTP {status}'
    for u in sorted(entries.keys()|seen.keys()):
        s=entries.get(u); sources=sorted(s) if s else []
        if origin(u) not in origins:
            kind,note='outside scope','Origin not selected';copies=0
        elif s:
            active+=1;kind,note=state(u);copies=sum(s.values())
            for src in sources:
                groups[src]['unique URLs']+=1;groups[src][kind]+=1
                if s[src]>1:groups[src]['repeated rows']+=s[src]-1
                if len(sources)>1:groups[src]['shared URLs']+=1
            if len(sources)>1:stats['shared URLs']+=1
            if copies>len(sources):stats['repeated rows']+=copies-len(sources)
        else:
            observed,detail=state(u);kind,note='crawl only',f'{observed}: {detail}';copies=0
        stats[kind]+=1
        rows.append(dict(url=u,kind=kind,note=note,sitemaps=sources,membership_rows=copies,shared=len(sources)>1 and kind!='outside scope'))
    if not active:raise ValueError('No sitemap URL matches the selected origins')
    stats['sitemap URLs']=active
    return dict(summary=dict(sorted(stats.items())),groups={s:dict(sorted(c.items())) for s,c in sorted(groups.items())},rows=rows)


def report(data):
    h=lambda v:escape(str(v))
    row=lambda *vals:'<tr>'+''.join('<td>'+h(v)+'</td>' for v in vals)+'</tr>'
    table=lambda heads,rows:'<section><table><thead><tr>'+''.join('<th>'+h(v)+'</th>' for v in heads)+'</tr></thead><tbody>'+rows+'</tbody></table></section>'
    stats=data['summary']
    keys=['sitemap URLs','healthy','redirected','stale','not observed','shared URLs','repeated rows','crawl only']
    cards=''.join(f'<article><b>{stats.get(k,0)}</b>{h(k[:1].upper()+k[1:])}</article>' for k in keys)
    group_rows=''.join(row(s,group['unique URLs'],group.get('healthy',0),group.get('redirected',0),group.get('stale',0),group.get('not observed',0),group.get('shared URLs',0),group.get('repeated rows',0)) for s,group in data['groups'].items())
    priority={'conflicting observations':0,'stale':1,'redirected':2,'redirect unresolved':3,'non-200':4,'crawl error':5,'not observed':6,'crawl only':7,'healthy':8,'outside scope':9}
    items=''.join(row(r['kind'],r['url'],', '.join(r['sitemaps']),r['membership_rows'],('Shared membership. ' if r['shared'] else '')+r['note']) for r in sorted(data['rows'],key=lambda r:(priority[r['kind']],r['url'])))
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sitemap Inventory Reconciliation</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#102034;color:#edf6ff;font:15px/1.42 system-ui}}main{{max-width:1230px;margin:auto;padding:24px 16px}}h1{{font-size:clamp(30px,5vw,47px);margin:.3rem 0}}p{{color:#c9d9e9}}small,b{{color:#9ae9d0}}b{{font-size:26px;display:block}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));gap:9px}}article,section{{background:#1a324d;border:1px solid #3d5a75;border-radius:9px;padding:10px}}section{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;text-align:left}}td,th{{padding:7px 8px;vertical-align:top;border-bottom:1px solid #3d5a75;overflow-wrap:anywhere}}th{{color:#bfe5f7;white-space:nowrap}}td:first-child{{min-width:112px}}</style><main><small>ADVERTOOLS / OFFLINE INVENTORY CHECK</small><h1>Sitemap Inventory Reconciliation</h1><p>Saved sitemap memberships vs. crawl observations. Not observed is not the same as a confirmed 404 or 410.</p><div class="cards">{cards}</div><h2>Sitemap groups</h2>{table(('Sitemap','URLs','Healthy','Redirected','Stale','Not observed','Shared','Repeated rows'),group_rows)}<h2>URL findings</h2>{table(('Observation','URL','Sitemaps','Rows','Evidence'),items)}</main></html>'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('sitemap_csv',type=Path);p.add_argument('crawl_jsonl',type=Path)
    p.add_argument('--origin',action='append',required=True,type=scope);p.add_argument('--json',type=Path,required=True);p.add_argument('--html',type=Path,required=True)
    a=p.parse_args()
    try:
        if a.json.resolve()==a.html.resolve() or a.json.exists() or a.html.exists():raise ValueError('Choose two distinct, new review output paths')
        result=reconcile(membership(a.sitemap_csv),observations(a.crawl_jsonl),set(a.origin))
        with a.json.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,ensure_ascii=False)
        with a.html.open('x',encoding='utf-8') as f:f.write(report(result))
    except (ValueError,OSError) as ex:p.error(str(ex))
    for k,v in result['summary'].items():print(f'{k}: {v}')

if __name__=='__main__':main()
