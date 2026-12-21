# SPDX-License-Identifier: MIT
"""Review explicit next-page links in a local, ordered category capture manifest."""
import argparse
from collections import Counter, deque
import json
from pathlib import Path
from urllib.parse import urldefrag, urlsplit

from scrapy.http import HtmlResponse


def parse_next(path, page):
    text=path.read_text(encoding='utf-8-sig')
    if not text.strip():raise ValueError('Empty capture')
    response=HtmlResponse(page,body=text.encode(),encoding='utf-8')
    targets=[]; invalid=0
    for tag in response.css('a[href], link[href]'):
        attr=tag.attrib
        rel=attr.get('rel','').lower().split()
        if 'next' not in rel and 'data-pagination-next' not in attr:continue
        href=attr['href'].strip()
        try:
            target=urldefrag(response.urljoin(href))[0] if href else ''
            parsed=urlsplit(target)
            if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username is not None:
                raise ValueError('Not a web destination')
            _=parsed.port
        except ValueError:
            invalid+=1;continue
        targets.append(target)
    return targets, invalid


def identify(rows, invalid_by_page=None):
    """Rows are ordered from the category entry. None means no usable outgoing evidence."""
    urls=[url for url,_ in rows]; positions={u:i for i,u in enumerate(urls)}; links=dict(rows)
    invalid_by_page=invalid_by_page or {}
    issues=[]; reached={urls[0]}; pending=deque([urls[0]])
    while pending:
        src=pending.popleft()
        for target in links[src] or ():
            if target in positions and target not in reached:
                reached.add(target);pending.append(target)
    frontier=[u for u in urls if u in reached and links[u] is None]
    def add(kind, source, **extra):issues.append(dict(kind=kind,source=source,**extra))
    for i,(src,targets) in enumerate(rows):
        if targets is None:
            add('unknown_capture',src);continue
        if invalid_by_page.get(src):add('invalid_next_target',src,count=invalid_by_page[src])
        expect=urls[i+1] if i+1<len(urls) else None
        if expect is not None and expect not in targets:add('missing_expected_next',src,target=expect)
        for target,count in sorted(Counter(targets).items()):
            if count>1:add('repeated_target',src,target=target,count=count)
            if target not in positions:add('outside_plan',src,target=target);continue
            j=positions[target]
            if j==i:add('self_link',src,target=target)
            if j<i:add('backward_next',src,target=target)
            if j>i+1:add('skipped_pages',src,target=target,skipped=urls[i+1:j])
    for src in urls:
        if src not in reached:
            add('reachability_unknown' if frontier else 'orphan_in_capture',src)
    return {'known_reached':len(reached),'planned':len(urls),'unknown_frontier':frontier,
            'summary':dict(sorted(Counter(i['kind'] for i in issues).items())),'issues':issues}


def run(manifest):
    manifest=Path(manifest).resolve(); groups=json.loads(manifest.read_text(encoding='utf-8-sig'))
    if not isinstance(groups,dict) or not groups:raise ValueError('Expected an object keyed by category.')
    result={}
    for category, pages in groups.items():
        if not isinstance(pages,list) or not pages or len(pages)>250:raise ValueError('Each category needs 1 to 250 ordered pages.')
        seen=set();rows=[];invalid_by_page={}
        for row in pages:
            if not isinstance(row,dict) or not isinstance(row.get('url'),str):raise ValueError('Each row needs a URL.')
            u=row['url']; p=urlsplit(u)
            if p.scheme not in ('http','https') or not p.hostname or p.username is not None or '#' in u or u in seen:
                raise ValueError('Use unique absolute HTTP(S) URLs without credentials or fragments.')
            seen.add(u); targets=None
            try:
                if row.get('status')==200 and isinstance(row.get('html'),str):
                    path=(manifest.parent/row['html']).resolve()
                    if path.is_relative_to(manifest.parent):targets,invalid_by_page[u]=parse_next(path,u)
            except (ValueError,OSError,UnicodeError):pass
            rows.append((u,targets))
        result[category]=identify(rows,invalid_by_page)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest');a=p.parse_args()
    try:report=run(a.manifest)
    except (ValueError,OSError) as e:p.exit(2,f'Invalid manifest: {e}\n')
    print(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2))

if __name__=='__main__':main()
