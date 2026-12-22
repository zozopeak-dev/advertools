# SPDX-License-Identifier: MIT
"""Compare img alt attributes in paired local HTML snapshots. Never crawl the web."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import urldefrag, urlsplit

from scrapy.http import HtmlResponse


STATES = ('described', 'missing', 'blank', 'decorative_hint')
REVIEW = {'missing', 'blank'}


def inventory(response):
    images = []
    for node in response.css('img'):
        a = node.attrib
        asset = (a.get('src') or a.get('data-src') or '').strip()
        malformed = False
        try:
            parsed = response.urljoin(asset) if asset else ''
            url = urlsplit(parsed)
            if url.scheme in ('http', 'https'):
                if not url.hostname:
                    raise ValueError('HTTP image URL has no host')
                url.port  # Reject an invalid or overflowing port before using the asset as a key.
                asset = urldefrag(parsed)[0]
            else:
                asset = ''
        except ValueError:
            asset, malformed = '', True
        hint = a.get('role', '').strip().lower() in ('none', 'presentation') or a.get('aria-hidden', '').strip().lower() == 'true'
        text = a.get('alt')
        state = ('missing' if text is None else 'described' if text.strip() else 'decorative_hint' if hint else 'blank')
        image = {'key': (a.get('data-audit-key') or a.get('id') or '').strip(), 'asset': asset, 'alt': text, 'state': state}
        if malformed:
            image['asset_issue'] = 'malformed_url'
        images.append(image)
    # Avoid occurrence/order-based matching when the same asset or ID is used more than once.
    return images


def compare(before, after):
    def index(rows):
        out = defaultdict(list)
        for row in rows:
            if row['key']:key = ('marker', row['key'])
            elif row['asset']:key = ('asset', row['asset'])
            else:key = ('unidentified', '')
            out[key].append(row)
        return out
    left, right = index(before), index(after)
    result = []
    for key in sorted(left.keys() | right.keys()):
        a,b = left.get(key, []), right.get(key, [])
        if key[0] == 'unidentified' or len(a) > 1 or len(b) > 1:
            result.append({'key_type':key[0], 'key':key[1], 'change':'ambiguous_match', 'before_count':len(a), 'after_count':len(b)})
            continue
        a,b = (a[0] if a else None), (b[0] if b else None)
        if not a: change = 'introduced'
        elif not b: change = 'removed'
        elif a['state'] != b['state']:
            change = 'regression' if b['state'] in REVIEW and a['state'] not in REVIEW else 'resolved_attribute' if a['state'] in REVIEW and b['state'] not in REVIEW else 'status_changed'
        elif a['asset'] != b['asset'] or a['alt'] != b['alt']: change = 'content_changed'
        else: change = 'unchanged'
        result.append({'key_type':key[0], 'key':key[1], 'change':change, 'before':a, 'after':b})
    return result


def read_capture(root, page, capture):
    if capture is None or (isinstance(capture, dict) and capture.get('status') != 200):
        return None, 'not captured' if capture is None else 'saved status is not 200'
    if not isinstance(capture, dict) or not isinstance(capture.get('html'), str):
        return None, 'missing HTML path'
    try:
        path = (root / capture['html']).resolve()
        if not path.is_relative_to(root): return None, 'HTML path is outside the manifest folder'
        text = path.read_text(encoding='utf-8-sig')
        if not text.strip(): return None, 'HTML is empty'
        response = HtmlResponse(url=page, body=text.encode('utf-8'), encoding='utf-8')
        return inventory(response), None
    except (OSError, UnicodeError, ValueError):
        return None, 'HTML could not be read'


def run(manifest):
    manifest = Path(manifest).resolve(); rows = json.loads(manifest.read_text(encoding='utf-8-sig'))
    if not isinstance(rows,list) or not rows: raise ValueError('Manifest must be a nonempty list of pages.')
    templates = defaultdict(lambda: {'comparable_pages':0, 'unknown_pages':0, 'before':Counter(), 'after':Counter(), 'changes':Counter()})
    pages = []; seen = set()
    for row in rows:
        if not isinstance(row,dict) or not all(isinstance(row.get(k),str) and row[k].strip() for k in ('page','template')):
            raise ValueError('Each row needs page URL and template strings.')
        page, name = row['page'], row['template']; addr = urlsplit(page)
        if addr.scheme not in ('https','http') or not addr.hostname or page in seen or addr.username is not None:
            raise ValueError('Page URLs must be distinct absolute HTTP(S) URLs without credentials.')
        seen.add(page); stats=templates[name]
        left,lerr = read_capture(manifest.parent,page,row.get('before'))
        right,rerr = read_capture(manifest.parent,page,row.get('after'))
        info={'page':page,'template':name}
        if lerr or rerr:
            stats['unknown_pages']+=1; info['unknown']={k:v for k,v in [('before',lerr),('after',rerr)] if v}
        else:
            stats['comparable_pages']+=1
            stats['before'].update(r['state'] for r in left); stats['after'].update(r['state'] for r in right)
            info['changes']=compare(left,right); stats['changes'].update(r['change'] for r in info['changes'])
            invalid = {side: sum('asset_issue' in r for r in images) for side, images in [('before', left), ('after', right)]}
            if any(invalid.values()):
                info['invalid_asset_urls'] = invalid
        pages.append(info)
    for stats in templates.values():
        for side in ('before','after'):
            stats[side]={key:stats[side][key] for key in STATES}
    return {'templates':dict(templates),'pages':pages}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest',type=Path);args=p.parse_args()
    try:result=run(args.manifest)
    except (OSError,UnicodeError,ValueError) as exc:p.exit(2,f'Cannot compare captures: {exc}\n')
    print(json.dumps(result,indent=2,ensure_ascii=False,sort_keys=True))


if __name__=='__main__': main()
