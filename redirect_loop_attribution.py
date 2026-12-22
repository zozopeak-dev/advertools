"""Trace redirect loops in saved HTTP observations and simulate candidate fixes offline."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

REDIRECTS = {301,302,303,307,308}


def address(value: str) -> str:
    if not isinstance(value,str) or not value.strip() or any(c.isspace() for c in value.strip()):
        raise ValueError('Expected one absolute HTTP(S) URL.')
    pieces=urlsplit(value.strip())
    if pieces.scheme not in {'http','https'} or not pieces.hostname or pieces.username is not None:
        raise ValueError('Expected HTTP(S) URL without credentials.')
    host=f'[{pieces.hostname}]' if ':' in pieces.hostname else pieces.hostname
    port=pieces.port
    if port is not None and port!=(443 if pieces.scheme=='https' else 80):host+=f':{port}'
    return urlunsplit((pieces.scheme,host,pieces.path or '/',pieces.query,''))


def graph(observations: list[dict]) -> dict[str, tuple[str,str | None]]:
    paths=defaultdict(set)
    for o in observations:
        u=address(o['url']);status=o.get('status')
        if type(status) is int and status in REDIRECTS:
            location=o.get('location')
            if isinstance(location,str) and location.strip():
                try:
                    loc=location.strip()
                    resolved=urljoin(u,loc)
                    # urllib may retain the base query on an explicit bare '?'.
                    _, mark, query=loc.split('#',1)[0].partition('?')
                    if mark and not query:
                        parts=urlsplit(resolved)
                        resolved=urlunsplit((parts.scheme,parts.netloc,parts.path,'',parts.fragment))
                    value=address(resolved)
                except ValueError:value=None
            else:value=None
            paths[u].add(('edge',value) if value is not None else ('invalid_location',None))
        elif type(status) is int and 200<=status<300:paths[u].add(('terminal',None))
        elif status is None or (type(status) is int and (status in {408,429} or 500<=status<=599)):
            paths[u].add(('capture_unavailable',None))
        elif status in (404,410) and type(status) is int:paths[u].add(('observed_not_found',None))
        else:paths[u].add(('uncertain_status',None))
    return {u:next(iter(rows)) if len(rows)==1 else ('conflicting_capture',None) for u,rows in paths.items()}


def classify(edges: dict[str,tuple[str,str | None]], seeds: list[str]) -> dict:
    known={}
    loops=defaultdict(lambda:dict(members=[],inbound=[]))
    for seed in seeds:
        u=seed;trail=[];position={}
        while True:
            if u in known:
                state,target,depth=known[u]
                break
            if u in position:
                entry=position[u]; cycle=trail[entry:]
                first=cycle.index(min(cycle));target=tuple(cycle[first:]+cycle[:first]);state='reaches_loop';depth=0
                for member in cycle:known[member]=('loop_member',target,0)
                trail=trail[:entry];break
            node,v=edges.get(u,('uncaptured_target',None))
            if node!='edge':
                state,target,depth=node,u,0
                known[u]=(state,target,0);break
            position[u]=len(trail);trail.append(u);u=v
        for earlier in reversed(trail):
            depth+=1
            if state in {'loop_member','reaches_loop'}:state='reaches_loop'
            known[earlier]=(state,target,depth)
    outcomes={}
    for seed in seeds:
        state,target,hops=known[seed];rec={'state':state,'hops_to_outcome':hops}
        if state in {'loop_member','reaches_loop'}:
            rec['loop']=list(target);loops[target]['members']=list(target)
            if state=='reaches_loop':loops[target]['inbound'].append(seed)
        else:rec['destination']=target
        outcomes[seed]=rec
    return {'outcomes':outcomes,'loops':[loops[k] for k in sorted(loops)],'counts':dict(sorted(Counter(x['state'] for x in outcomes.values()).items()))}


def review(manifest: dict) -> dict:
    edges=graph(manifest['observations'])
    requested=manifest.get('seeds',sorted(edges))
    if not isinstance(requested,list):raise ValueError('Seeds must be a list of URL strings.')
    seeds=sorted({address(u) for u in requested})
    result=classify(edges,seeds)
    proposed={}
    for item in manifest.get('proposals',[]):
        source=address(item['source']);target=address(item['target']);label=item['label']
        if not isinstance(label,str) or not label.strip() or label in proposed:raise ValueError('Proposal labels must be unique and nonempty.')
        if edges.get(source,(None,None))[0]!='edge':
            proposed[label]={'state':'unsupported_change','reason':'source must have one observed redirect'};continue
        if edges.get(target,(None,None))[0]!='terminal':
            proposed[label]={'state':'unsupported_change','reason':'target must be an observed 2xx endpoint'};continue
        candidate=edges|{source:('edge',target)}
        after=classify(candidate,seeds)
        resolved=[u for u in seeds if result['outcomes'][u]['state'] in {'loop_member','reaches_loop'} and after['outcomes'][u]['state']=='terminal']
        proposed[label]={'state':'simulated_only','source':source,'target':target,'loop_affected_seeds_resolved':resolved,'remaining_loop_count':len(after['loops'])}
    return result|{'proposals':proposed}


def main()->int:
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest',type=Path);p.add_argument('--strict',action='store_true',help='Exit 2 on an observed loop; unknown outcomes remain visible')
    a=p.parse_args()
    try: result=review(json.loads(a.manifest.read_text(encoding='utf-8')))
    except (OSError,KeyError,TypeError,ValueError,AttributeError) as e:p.error(str(e))
    print(json.dumps(result,indent=2,ensure_ascii=False))
    return 2 if a.strict and result['loops'] else 0


if __name__=='__main__':raise SystemExit(main())
