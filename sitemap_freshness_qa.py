"""Check saved sitemap lastmod values against observed page-version windows."""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
UTC=timezone.utc
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

NS='{http://www.sitemaps.org/schemas/sitemap/0.9}'
STAMP=re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)\Z',re.ASCII)
DAY=re.compile(r'\d{4}-\d\d-\d\d\Z',re.ASCII)


def moment(value):
    if not isinstance(value,str) or not STAMP.fullmatch(value):
        raise ValueError('timestamp requires an explicit offset')
    if value.endswith("Z"):
        value = value[:-1]+"+00:00"
    value = re.sub(r"\.(\d+)", lambda m: "."+m[1].ljust(6,"0"), value)
    return datetime.fromisoformat(value).astimezone(UTC)


def declared(value):
    if DAY.fullmatch(value):
        start=datetime.combine(date.fromisoformat(value),time(),UTC)
        return start,start+timedelta(days=1),'date'
    start=moment(value)
    # No guessed seconds when the timestamp was published with minute precision.
    clock=re.split(r"[Z+-]",value.split("T",1)[1],maxsplit=1)[0]
    width=timedelta(minutes=1) if clock.count(':')==1 else timedelta(microseconds=1)
    return start,start+width,'minute' if clock.count(':')==1 else 'timestamp'


def entries(text):
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)\b',text,re.I):
        raise ValueError('only plain saved sitemap XML is supported; no DTD or entities')
    root=ET.fromstring(text)
    if root.tag not in {NS+'urlset','urlset'}:
        raise ValueError('use a saved sitemap urlset document, not a sitemap index')
    ns=NS if root.tag.startswith(NS) else ''
    answer=defaultdict(list)
    for node in root.findall(ns+'url'):
        locs=node.findall(ns+'loc');mods=node.findall(ns+'lastmod')
        if len(locs)!=1 or not (locs[0].text or '').strip():
            raise ValueError('every url row requires exactly one nonblank loc')
        answer[locs[0].text.strip()].append([(m.text or '').strip() for m in mods])
    return answer


def versions(items, sitemap_time):
    by_url=defaultdict(dict)
    conflicted=defaultdict(set)
    for row in items:
        url=row['url'];at=moment(row['at']); status=row.get('status'); version=row.get('version')
        if at>sitemap_time:
            continue
        # Preserve failed observations as a separate chronological event.
        version=version if type(status) is int and 200<=status<300 and isinstance(version,str) and version.strip() else None
        if at in by_url[url] and by_url[url][at]!=version:
            conflicted[url].add(at)
        by_url[url][at]=version
    return {url:[(ts,vs,ts in conflicted[url]) for ts,vs in sorted(events.items())] for url,events in by_url.items()}


def assess(mods, history, at):
    if len(mods)!=1 or len(mods[0])>1:return 'ambiguous_lastmod'
    if not mods[0] or not mods[0][0]:return 'missing_lastmod'
    try: lo,hi,_=declared(mods[0][0])
    except (OverflowError,ValueError):return 'invalid_lastmod'
    if lo>at:return 'future_lastmod'
    if not history or history[-1][1] is None or history[-1][2]:return 'latest_capture_unavailable'
    new_at,new_version,_=history[-1]
    if len(history)<2 or history[-2][1] is None or history[-2][2]:return 'prior_capture_unavailable'
    old_at,old_version,_=history[-2]
    if new_version==old_version:return 'content_unchanged'
    # Version changed in (old_at,new_at]. A declaration wholly before that
    # interval is stale; one contained in it is compatible, not independently proved.
    if hi<=old_at+timedelta(microseconds=1):return 'confirmed_stale'
    if lo>new_at:return 'lastmod_after_latest_page_capture'
    if lo<=old_at or hi>new_at+timedelta(microseconds=1):return 'insufficient_lastmod_precision'
    return 'compatible_change_window'


def review(xml, manifest):
    at=moment(manifest['sitemap_observed_at']); history=versions(manifest['captures'],at)
    pages=[]
    for url,mods in sorted(entries(xml).items()):
        observations=history.get(url,[])
        pages.append({'url':url,'lastmod':mods[0][0] if len(mods)==1 and len(mods[0])==1 else None,
            'current_capture_at':observations[-1][0].isoformat() if observations else None,
            'prior_capture_at':observations[-2][0].isoformat() if len(observations)>1 else None,
            'state':assess(mods,observations,at)})
    counts=dict(sorted(Counter(p['state'] for p in pages).items()))
    return {'pages':pages,'counts':counts}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('sitemap',type=Path);p.add_argument('manifest',type=Path);p.add_argument('--strict',action='store_true');args=p.parse_args(argv)
    try: out=review(args.sitemap.read_text(encoding='utf-8-sig'),json.loads(args.manifest.read_text(encoding='utf-8-sig')))
    except (OSError,UnicodeError,ET.ParseError,KeyError,TypeError,OverflowError,ValueError) as exc:p.error(str(exc))
    print(json.dumps(out,ensure_ascii=False,indent=2))
    hard={'confirmed_stale','future_lastmod','invalid_lastmod','ambiguous_lastmod'}
    return 2 if args.strict and out['counts'].keys() & hard else 0


if __name__=='__main__':raise SystemExit(main())
