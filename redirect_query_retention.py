# SPDX-License-Identifier: MIT
"""Check recorded redirect Locations for query retention without fetching URLs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit

REDIRECTS={301,302,303,307,308}


def normalize(raw):
    p=urlsplit(raw)
    if p.scheme not in ('http','https') or not p.hostname or p.username is not None:raise ValueError('Invalid or non-web URL.')
    host='['+p.hostname+']' if ':' in p.hostname else p.hostname
    if p.port not in (None,443 if p.scheme=='https' else 80):host+=f':{p.port}'
    return urlunsplit((p.scheme,host,p.path or '/',p.query,''))


def resolve_location(current, location):
    location=location.strip()
    joined=urljoin(current,location)
    # urllib can inherit the old query for a query-only reference with an empty query.
    if location.partition('#')[0].endswith('?') and not location.partition('#')[0].partition('?')[2]:
        parts=urlsplit(joined)
        joined=urlunsplit((parts.scheme,parts.netloc,parts.path,'',parts.fragment))
    return normalize(joined)


def query(raw):
    text=urlsplit(raw).query
    if re.search(r'%(?![0-9a-fA-F]{2})',text):raise ValueError('Malformed query encoding.')
    return Counter(parse_qsl(text,keep_blank_values=True,errors='strict',max_num_fields=500))


def compare(source, target, keep, drop):
    src,dst=query(source),query(target); issues=[]
    for key in sorted(keep):
        a=Counter({(k,v):n for (k,v),n in src.items() if k==key});b=Counter({(k,v):n for (k,v),n in dst.items() if k==key})
        if a!=b:issues.append({'parameter':key,'kind':'keep_mismatch','missing_values':sum((a-b).values()),'unexpected_values':sum((b-a).values())})
    for key in sorted(drop):
        n=sum(n for (k,_),n in dst.items() if k==key)
        if n:issues.append({'parameter':key,'kind':'drop_mismatch','unexpected_values':n})
    return issues


def audit(case):
    if not isinstance(case,dict) or not isinstance(case.get('code'),str) or not re.fullmatch('[A-Z][A-Z0-9-]{0,19}',case['code']):raise ValueError('Invalid case code.')
    raw=case.get('start'); hops=case.get('hops'); keep=case.get('keep',[]);drop=case.get('drop',[])
    if not isinstance(raw,str) or not isinstance(hops,list) or len(hops)>50:raise ValueError('Expected a starting URL and up to 50 saved hops.')
    if any(not isinstance(x,list) or len(x)>30 or any(not isinstance(k,str) or not re.fullmatch('[A-Za-z0-9_.~-]{1,60}',k) for k in x) for x in (keep,drop)) or set(keep)&set(drop):raise ValueError('Invalid or conflicting policy keys.')
    initial=normalize(raw);current=initial;seen={initial};review=[];result={'case':case['code'],'state':'incomplete','hops':review}
    query(initial)
    for i,hop in enumerate(hops,1):
        if not isinstance(hop,dict) or type(hop.get('status')) is not int:raise ValueError('Each saved hop needs an integer status.')
        status=hop['status'];event={'hop':i,'status':status};review.append(event)
        if status in REDIRECTS:
            dest=hop.get('location')
            if not isinstance(dest,str) or not dest.strip():event['reason']='Location missing';break
            try:
                target=resolve_location(current,dest); event['issues']=compare(initial,target,keep,drop)
            except (ValueError,UnicodeError):event['reason']='Unusable Location or query encoding';break
            if target in seen:event['reason']='Repeated URL in redirect chain';result['state']='loop';break
            seen.add(target);current=target
        elif 200<=status<300 and i==len(hops):
            result['state']='complete' if i>1 else 'no_redirect_observed';break
        else:
            event['reason']='No final success verified';break
    count=sum(len(x.get('issues',[])) for x in review)
    result.update(finding_count=count, verdict='issues observed' if count else 'pass' if result['state']=='complete' else 'unknown')
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('capture',type=Path);args=ap.parse_args()
    try:
        rows=json.loads(args.capture.read_text(encoding='utf-8-sig'))
        if not isinstance(rows,list) or not 1<=len(rows)<=1000:raise ValueError('Expected 1 to 1,000 cases.')
        report=[audit(x) for x in rows]
        if len({item['case'] for item in report})!=len(report):raise ValueError('Case codes must be unique.')
    except (OSError,ValueError):ap.exit(2,'Cannot review capture: invalid input or unreadable file.\n')
    print(json.dumps(report,indent=2,ensure_ascii=False))

if __name__=='__main__':main()
