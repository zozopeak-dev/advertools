# SPDX-License-Identifier: MIT
"""Audit declared canonical clusters using saved Advertools crawl results."""
import argparse
from collections import Counter, defaultdict
from html import escape
import json
from pathlib import Path
from urllib.parse import urljoin, urlsplit


def absolute(value):
    if not isinstance(value,str) or not value or any(c.isspace() or ord(c)<32 or c=='\\' for c in value):
        raise ValueError('expected an absolute HTTP(S) URL')
    p=urlsplit(value)
    if p.scheme not in ('http','https') or not p.hostname or p.username is not None or '#' in value:
        raise ValueError('expected an HTTP(S) URL without credentials or a fragment')
    _=p.port
    return value


def load(path):
    data={}
    with path.open(encoding='utf-8-sig') as f:
        for n,line in enumerate(f,1):
            if not line.strip():continue
            try:
                r=json.loads(line)
                if not isinstance(r,dict):raise ValueError('expected an object')
                u=absolute(r.get('url'));status=r.get('status');raw=r.get('canonical');base=r.get('document_base')
                if type(status) is not int or not 100<=status<=599:raise ValueError('HTTP status must be an integer')
                if raw is not None and not isinstance(raw,str):raise ValueError('canonical must be an Advertools text field')
                if base is not None:absolute(base)
                if u in data:raise ValueError('repeated URL; reconcile duplicate captures first')
                data[u]=(status,raw,base)
            except ValueError as ex:raise ValueError(f'Crawl line {n}: {ex}') from ex
    if not data:raise ValueError('No crawl rows found')
    return data


def declaration(url,status,raw,base):
    if status!=200:return 'unavailable',None,f'HTTP {status}'
    if raw is None or not raw.strip():return 'missing declaration',None,'No nonempty canonical captured'
    choices=raw.split('@@')
    if len(choices)>1:return 'multiple declarations',None,f'{len(choices)} declarations in saved crawl'
    token=choices[0].strip()
    try:
        if any(c.isspace() or ord(c)<32 or c=='\\' for c in token):raise ValueError('malformed canonical URL')
        parsed=urlsplit(token)
        if not parsed.scheme:
            if not base:return 'relative without base',None,'Saved capture lacks document_base'
            token=urljoin(base,token)
        target=absolute(token)
    except ValueError:return 'invalid declaration',None,'Not a usable absolute HTTP(S) target'
    return ('self',target,'Self-declared HTTP 200') if target==url else ('edge',target,'')


def review(rows,plans=None):
    plans=plans or {}
    nodes={u:declaration(u,*d) for u,d in rows.items()}
    memo={}
    for source in sorted(nodes):
        if source in memo:continue
        stack=[];pos={};cur=source
        while cur not in memo:
            if cur in pos:
                idx=pos[cur];cycle=stack[idx:];rep=min(cycle)
                for u in cycle:memo[u]=('loop',rep,len(cycle))
                stack=stack[:idx];break
            if cur not in nodes:
                memo[cur]=('not captured',cur,0);break
            state,target,_=nodes[cur]
            if state!='edge':memo[cur]=(state,cur,0);break
            pos[cur]=len(stack);stack.append(cur);cur=target
        state,terminal,hops=memo[cur]
        for u in reversed(stack):
            hops+=1;memo[u]=(state,terminal,hops)
    cluster=defaultdict(list);data=[];stats=Counter()
    for url in sorted(nodes.keys()|plans.keys()):
        s,direct,note=nodes.get(url,('not captured',None,'Planned source not observed'))
        end,terminal,hops=memo.get(url,('not captured',url,0))
        if s=='edge':
            if end=='self':s='consolidated' if hops==1 else 'chain';cluster[terminal].append(url)
            elif end=='loop':s='loop';note='Reaches a cycle; representative URL shown'
            else:s='target '+end;note=nodes[terminal][2] if terminal in nodes else 'No saved response for this target'
        expected=plans.get(url)
        plan=None
        if expected:
            if end!='self':plan='unverified'
            elif terminal!=expected:plan='different target'
            elif hops>1:plan='matches via chain'
            else:plan='matches'
            stats['plan '+plan]+=1
        stats[s]+=1
        data.append(dict(url=url,status=s,direct_target=direct,terminal=terminal,hops=hops,note=note,
                         raw=rows[url][1] if url in rows else None,expected=expected,plan=plan))
    return dict(summary=dict(sorted(stats.items())),rows=data,clusters={k:sorted(v) for k,v in sorted(cluster.items())})


def review_html(report):
    h=lambda v:escape(str(v))
    row=lambda *values:'<tr>'+''.join('<td>'+h('' if v is None else v)+'</td>' for v in values)+'</tr>'
    table=lambda heads,items:'<section><table><thead><tr>'+''.join('<th>'+h(v)+'</th>' for v in heads)+'</tr></thead><tbody>'+items+'</tbody></table></section>'
    stats=report['summary'];keys=['self','consolidated','chain','loop','multiple declarations','target unavailable','target not captured']
    cards=''.join(f'<article><b>{stats.get(k,0)}</b>{h(k.capitalize())}</article>' for k in keys)
    details=''.join(row(d['status'],d['url'],d['direct_target'],d['terminal'] if d['terminal']!=d['url'] or d['status']=='loop' else None,d['hops'],d['plan'],d['note']) for d in sorted(report['rows'],key=lambda d:(d['status']=='self',d['status']=='consolidated',d['url'])))
    clusters=''.join(row(k,len(v),' · '.join(v)) for k,v in report['clusters'].items()) or '<tr><td colspan="3">No observed clusters resolving to self-canonical targets.</td></tr>'
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Canonical Cluster Review</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#0f1e32;color:#eff7ff;font:15px/1.45 system-ui}}main{{max-width:1260px;margin:auto;padding:24px 18px}}h1{{font-size:clamp(30px,5vw,49px);margin:.2rem 0}}p{{color:#c8dbef}}small,b{{color:#a9efdb}}b{{display:block;font-size:26px}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:9px}}article,section{{background:#1c344d;border:1px solid #3c5b78;border-radius:10px;padding:10px}}section{{overflow:auto}}table{{border-collapse:collapse;width:100%;text-align:left}}th,td{{padding:8px 7px;border-bottom:1px solid #3c5b78;vertical-align:top;overflow-wrap:anywhere}}th{{color:#c7edfa;white-space:nowrap}}td:first-child{{min-width:126px}}td:nth-child(6){{min-width:105px}}</style><main><small>ADVERTOOLS / SAVED CRAWL REVIEW</small><h1>Canonical Cluster Review</h1><p>These are observed declarations, not search-engine-selected canonicals. Chains and loops stay visible even if a plan names a target.</p><div class="cards">{cards}</div><h2>Declarations and plan checks</h2>{table(('Outcome','Page','Declared target','Reached URL / cycle','Hops','Plan','Evidence'),details)}<h2>Clusters with an observed self-canonical target</h2>{table(('Canonical target','Other pages','Observed members'),clusters)}</main></html>'''


def policy(path):
    if path is None:return {}
    obj=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(obj,dict):raise ValueError('Plan must map source URLs to intended canonical URLs')
    return {absolute(u):absolute(v) for u,v in obj.items()}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('crawl',type=Path);p.add_argument('--plan',type=Path)
    p.add_argument('--json',type=Path,required=True);p.add_argument('--html',type=Path,required=True);a=p.parse_args()
    try:
        if a.json.resolve()==a.html.resolve() or a.json.exists() or a.html.exists():raise ValueError('Choose two distinct, new output paths')
        data=review(load(a.crawl),policy(a.plan))
        with a.json.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,ensure_ascii=False)
        with a.html.open('x',encoding='utf-8') as f:f.write(review_html(data))
    except (OSError,ValueError) as e:p.error(str(e))
    for k,v in data['summary'].items():print(f'{k}: {v}')

if __name__=='__main__':main()
