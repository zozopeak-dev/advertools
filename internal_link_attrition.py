# SPDX-License-Identifier: MIT
"""Audit link loss within an explicit cohort of saved HTML captures."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from scrapy.http import HtmlResponse


def target(raw):
    p=urlsplit(raw)
    if p.scheme not in ('http','https') or not p.hostname or p.username is not None:
        raise ValueError('Expected absolute HTTP(S) URL with no credentials.')
    default=443 if p.scheme=='https' else 80
    host=p.hostname
    netloc=f'[{host}]' if ':' in host else host
    if p.port is not None and p.port != default:netloc+=f':{p.port}'
    return urlunsplit((p.scheme,netloc,p.path or '/',p.query,'')),(p.scheme,host,p.port if p.port is not None else default)


def extract(page,raw):
    response=HtmlResponse(page,body=raw.encode(),encoding='utf-8'); own=target(page)[1]; urls=set()
    for href in response.css('a::attr(href)').getall():
        if not href.strip():continue
        try: link,origin=target(response.urljoin(href.strip()))
        except ValueError:continue
        if origin==own and link!=page:urls.add(link)
    return urls


def capture(root,page,item):
    if not isinstance(item,dict) or item.get('status')!=200 or not isinstance(item.get('html'),str):return None
    try:
        path=(root/item['html']).resolve()
        if not path.is_relative_to(root):return None
        text=path.read_text(encoding='utf-8-sig')
        return extract(page,text) if text.strip() else None
    except (OSError,ValueError):return None


def compare_cohort(snapshots):
    records=[];before=defaultdict(set);after=defaultdict(set);lost=defaultdict(set);missing_after=[];pair_count=0
    for page, left, right in snapshots:
        if left is not None:
            for u in left:before[u].add(page)
        if right is not None:
            for u in right:after[u].add(page)
        else:missing_after.append(page)
        record={'page':page}
        if left is None or right is None:
            record['unknown']=[k for k,v in [('before',left),('after',right)] if v is None]
        else:
            pair_count+=1;record.update(lost=sorted(left-right),added=sorted(right-left),retained=len(left&right))
            for u in left-right:lost[u].add(page)
        records.append(record)
    extinct=[]
    for u in sorted(before.keys()-after.keys()):
        had=before[u]
        gone=lost.get(u,())
        extinct.append({'target':u,'before_sources':sorted(had),'verified_lost_sources':sorted(gone),
                       'state':'zero_unverified' if missing_after else 'lost_all_in_cohort'})
    return {'comparable_pages':pair_count,'cohort_size':len(records),'missing_after':sorted(missing_after),
            'lost_edges':sum(len(r.get('lost',[])) for r in records),'added_edges':sum(len(r.get('added',[])) for r in records),
            'targets_now_unobserved':extinct,'pages':records}


def run(manifest):
    file=Path(manifest).resolve();rows=json.loads(file.read_text(encoding='utf-8-sig'))
    if not isinstance(rows,list) or not 1<=len(rows)<=2000:raise ValueError('Manifest needs 1 to 2,000 page rows.')
    snapshots=[];seen=set();site=None
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('page'),str):raise ValueError('Each row needs a page URL.')
        page,origin=target(row['page']);site=origin if site is None else site
        if page in seen or origin!=site:raise ValueError('Use distinct page URLs on one HTTP(S) origin.')
        seen.add(page);snapshots.append((page,capture(file.parent,page,row.get('before')),capture(file.parent,page,row.get('after'))))
    return compare_cohort(snapshots)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest');a=p.parse_args()
    try:r=run(a.manifest)
    except (OSError,ValueError) as e:p.exit(2,f'Cannot audit cohort: {e}\n')
    print(json.dumps(r,ensure_ascii=False,sort_keys=True,indent=2))

if __name__=='__main__':main()
