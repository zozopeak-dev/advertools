"""Offline SEO gate for a root-hosted static HTML build; Python 3.10+, stdlib."""
from __future__ import annotations
import argparse
from collections import defaultdict
from dataclasses import dataclass, asdict
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit
from xml.etree import ElementTree

MAX_FILE = 8 * 1024 * 1024
SCHEMA = 1


def read_text(path):
    with path.open('rb') as stream:
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError(f'{path.name} exceeds the 8 MiB per-file limit')
    return raw.decode('utf-8-sig')


def checked_file(root, file):
    if not file.resolve().is_relative_to(root):
        raise ValueError(f'Input points outside the build directory: {file.name}')
    return file


def parse_origin(value):
    parsed = urlsplit(value)
    if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or
        parsed.password or parsed.query or parsed.fragment or parsed.path not in {'/', ''}):
        raise ValueError('Use a root origin such as https://example.com (without a path or credentials).')
    parsed.port  # Reject malformed ports.
    return f'{parsed.scheme}://{parsed.netloc.lower()}'


def target(origin, base, value):
    try:
        parsed = urlsplit(urljoin(base, value))
        if parsed.scheme not in {'http', 'https'} or f'{parsed.scheme}://{parsed.netloc.lower()}' != origin:
            return None
        path = quote(unquote(parsed.path or '/'), safe="/-._~!$&'()*+,;=:@")
        return path, unquote(parsed.fragment)
    except ValueError:
        return None


def page_url(relative):
    if relative == 'index.html':
        return '/'
    suffix = '/index.html'
    if relative.endswith(suffix):
        return f'/{relative[:-len(suffix)]}/'
    return '/' + relative


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.title, self.canon, self.links, self.anchors = [], [], [], set()
        self.noindex = False
        self.base = None
        self._title = False
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = {k: v or '' for k, v in attrs}
        if a.get('id'):
            self.anchors.add(a['id'])
        if tag == 'title':
            self._title = True
        if tag == 'link' and 'canonical' in a.get('rel', '').lower().split():
            self.canon.append(a.get('href', '').strip())
        if tag == 'meta' and a.get('name', '').lower() in {'robots', 'googlebot'}:
            self.noindex |= bool({'noindex', 'none'} & set(a.get('content','').lower().replace(',', ' ').split()))
        if tag == 'base' and 'href' in a and self.base is None:
            self.base = a['href']
        if tag == 'a':
            if a.get('name'):
                self.anchors.add(a['name'])
            if a.get('href', '').strip():
                self.links.append(a['href'].strip())

    def handle_endtag(self, tag):
        if tag == 'title':
            self._title = False

    def handle_data(self, data):
        if self._title:
            self.title.append(data)


@dataclass(frozen=True, order=True)
class Issue:
    severity: str
    code: str
    page: str
    detail: str


def audit(directory, origin, crawl=None):
    root = Path(directory).resolve()
    origin = parse_origin(origin)
    if not root.is_dir():
        raise ValueError('Build directory does not exist.')
    issues = set()
    emit = lambda severity, code, page, detail: issues.add(Issue(severity, code, page, detail))
    files, pages, sitemap_paths = set(), {}, set()
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        checked_file(root, path)
        relative = quote(path.relative_to(root).as_posix(), safe='/-._~')
        files.add('/' + relative)
        if relative.lower().endswith(('.htm', '.html')):
            public_path = page_url(relative)
            pages[public_path] = Page(read_text(path))
    if not pages:
        raise ValueError('No HTML documents found in the build directory.')

    def canonical_path(path):
        if '/' + path.lstrip('/') in files:
            return page_url(path.lstrip('/'))
        return path

    def known(path):
        return path in files or canonical_path(path) in pages

    sitemap = root / 'sitemap.xml'
    if not sitemap.exists():
        emit('warning', 'missing-sitemap', '/sitemap.xml', 'No local sitemap.xml was found.')
    else:
        data = read_text(checked_file(root, sitemap))
        if '<!doctype' in data.lower() or '<!entity' in data.lower():
            raise ValueError('DTD and entity declarations are not supported in the sitemap.')
        doc = ElementTree.fromstring(data)
        if doc.tag.split('}')[-1] != 'urlset':
            raise ValueError('The local sitemap must be a single XML urlset. Sitemap indexes are not supported yet.')
        for urlnode in doc:
            if urlnode.tag.split('}')[-1] != 'url':
                continue
            for node in urlnode:
                if node.tag.split('}')[-1] != 'loc':
                    continue
                loc = (node.text or '').strip()
                link = target(origin, origin, loc)
                if not link or not loc.startswith(('https://', 'http://')) or link[1]:
                    emit('blocker', 'sitemap-url', '/sitemap.xml', f'Not an absolute, same-origin page URL: {loc or "(empty)"}')
                    continue
                key = canonical_path(link[0]); sitemap_paths.add(key)
                if key not in pages:
                    emit('blocker', 'sitemap-missing-page', key, 'Sitemap URL has no HTML document in the build.')
                elif pages[key].noindex:
                    emit('blocker', 'sitemap-noindex', key, 'Sitemap advertises this page but its meta robots says noindex.')
                elif link[0] != key:
                    emit('warning', 'sitemap-alias', link[0], f'List the preferred URL {key} instead.')

    titles, inbound = defaultdict(list), defaultdict(set)
    for url, page in pages.items():
        document_url = origin + url
        base = document_url
        if page.base is not None:
            try:
                candidate = urljoin(document_url, page.base)
                parsed_base = urlsplit(candidate)
                if parsed_base.scheme not in {'http', 'https'} or not parsed_base.hostname:
                    raise ValueError('unsupported base URL')
                parsed_base.port
                base = candidate
            except ValueError:
                emit('blocker', 'invalid-base', url, 'The document base URL is invalid. Other relative links were checked against the page URL.')
        title = ' '.join(''.join(page.title).split())
        if not page.noindex:
            if not title:
                emit('warning', 'missing-title', url, 'Indexable page has no title.')
            else:
                titles[title.casefold()].append(url)
            if sitemap.exists() and url not in sitemap_paths:
                emit('warning', 'not-in-sitemap', url, 'Indexable build page is absent from the sitemap.')
        if len(page.canon) > 1:
            emit('blocker', 'canonical-multiple', url, 'More than one canonical tag is present.')
        elif not page.canon and not page.noindex:
            emit('warning', 'missing-canonical', url, 'Indexable page has no canonical tag.')
        elif page.canon:
            dest = target(origin, base, page.canon[0]) if page.canon[0] else None
            if not dest or dest[1] or canonical_path(dest[0]) not in pages:
                emit('blocker', 'canonical-target', url, 'Canonical is empty, off-site, fragment-based or missing in the build.')
            elif sitemap_paths and url in sitemap_paths and dest[0] != url:
                emit('blocker', 'canonical-sitemap-conflict', url, f'Sitemap lists this page but canonical points to {dest[0]}.')
        for ref in page.links:
            link = target(origin, base, ref)
            if not link:
                continue
            dest, anchor = link
            key = canonical_path(dest)
            if not known(dest):
                emit('blocker', 'broken-link', url, f'Link has no build target: {dest}')
            elif key in pages:
                if url != key:
                    inbound[key].add(url)
                if anchor and not anchor.startswith(':~:text=') and anchor not in pages[key].anchors:
                    emit('warning', 'broken-fragment', url, f'Anchor not found: {dest}#{anchor}')
    for title, duplicates in titles.items():
        if len(duplicates) > 1:
            for url in duplicates:
                emit('warning', 'duplicate-title', url, f'{len(duplicates)} indexable pages share the title: {title}')
    for url, page in pages.items():
        if url != '/' and not page.noindex and not inbound[url]:
            emit('warning', 'no-internal-inbound', url, 'No link was found from a different HTML document in this build.')

    crawl_count = 0
    if crawl:
        with Path(crawl).open('r', encoding='utf-8-sig') as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict) or not isinstance(row.get('url'), str) or type(row.get('status')) is not int:
                    raise ValueError('Crawl JSONL rows must contain a URL string and integer status.')
                link = target(origin, origin, row['url'])
                if not link or not row['url'].startswith(('http://', 'https://')):
                    continue
                crawl_count += 1
                key = canonical_path(link[0]); status = row['status']
                if status == 200 and key not in pages and key not in files:
                    emit('blocker', 'crawl-url-removed', key, 'Saved crawl status was 200; no build target exists. Check deployment redirects.')
                elif status >= 400 and key in sitemap_paths:
                    emit('warning', 'crawl-sitemap-error', key, f'Saved crawl returned HTTP {status} for this sitemap URL; recheck after deployment.')
    return {'schema': SCHEMA, 'origin': origin, 'pages': len(pages), 'sitemap_urls': len(sitemap_paths),
            'crawl_rows': crawl_count, 'issues': [asdict(issue) for issue in sorted(issues)]}


def new_issues(report, previous=None):
    if previous is None:
        return report['issues']
    if (not isinstance(previous, dict) or previous.get('schema') != SCHEMA or
        previous.get('origin') != report['origin'] or not isinstance(previous.get('issues'), list)):
        raise ValueError('Baseline must be an audit JSON report for this origin and schema version.')
    key = lambda row: (row['severity'], row['code'], row['page'], row['detail'])
    seen = {key(row) for row in previous['issues']}
    return [row for row in report['issues'] if key(row) not in seen]


def make_html(report, active, passed, baseline):
    esc = lambda value: escape(str(value), quote=True)
    keys = {(row['severity'], row['code'], row['page'], row['detail']) for row in active}
    entries = []
    for row in report['issues']:
        key = tuple(row[name] for name in ('severity','code','page','detail'))
        state = ('New' if key in keys else 'Baseline') if baseline else 'Current'
        entries.append(f'<tr class="{"blocker" if row["severity"] == "blocker" else "warning"}">' + ''.join(f'<td>{esc(value)}</td>' for value in (*key, state)) + '</tr>')
    if not entries:
        entries = ['<tr><td colspan="5">No findings from these checks.</td></tr>']
    blockers = sum(row['severity'] == 'blocker' for row in active)
    warnings = len(active) - blockers
    result = 'PASS' if passed else 'BLOCKED'
    summary = 'New findings only affect the gate.' if baseline else 'All findings are compared with the selected gate threshold.'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SEO Release Audit | {result}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#0d1624;color:#edf5fb;font:1rem/1.55 system-ui}}main{{max-width:1100px;padding:2.7rem 1.1rem;margin:auto}}.label{{color:#8fe3d1;font-size:.82rem;letter-spacing:.13em;text-transform:uppercase}}h1{{font-size:clamp(2rem,5vw,3.2rem);margin:.25em 0}}p{{color:#c4d7e6}}.status{{display:inline-block;border-radius:.6rem;padding:.25rem .6rem;background:#{'13594e' if passed else '772f34'}}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:.55rem;margin:1.15rem 0}}.cards div{{background:#162637;padding:.75rem;border-radius:.75rem;border:1px solid #314a62}}strong{{font-size:1.5rem;display:block}}.table{{overflow:auto;border:1px solid #314a62;border-radius:.65rem}}table{{border-collapse:collapse;width:100%;min-width:660px;table-layout:fixed;text-align:left}}th:nth-child(1){{width:100px}}th:nth-child(2){{width:22%}}th:nth-child(3){{width:16%}}th:nth-child(5){{width:88px}}th,td{{padding:.6rem .7rem;border-bottom:1px solid #314a62;overflow-wrap:anywhere}}th{{background:#223b52}}tr:nth-child(even){{background:#142232}}td:first-child{{font-weight:700;color:#a2e9d9}}.blocker td:first-child{{color:#ffc3ba}}.warning td:first-child{{color:#ffe09f}}.scroll-tip{{display:none}}@media(max-width:700px){{.scroll-tip{{display:block;font-size:.9rem}}}}footer{{margin-top:1.2rem;color:#c4d7e6;font-size:.86rem}}
</style></head><body><main><div class="label">Advertools extension · Offline release gate</div><h1>SEO Release Audit</h1><p>{esc(report['origin'])} <b class="status">{result}</b></p><p>{summary}</p>
<div class="cards"><div><strong>{report['pages']}</strong>HTML pages</div><div><strong>{report['sitemap_urls']}</strong>Sitemap URLs</div><div><strong>{report['crawl_rows']}</strong>Saved crawl rows</div><div><strong>{blockers}</strong>Gate blockers</div><div><strong>{warnings}</strong>Gate warnings</div></div>
<h2>Checked findings</h2><p class="scroll-tip">Scroll the table sideways to see all columns.</p><div class="table" role="region" aria-label="Audit findings" tabindex="0"><table><thead><tr><th>Severity</th><th>Check</th><th>Page</th><th>Why it matters</th><th>State</th></tr></thead><tbody>{''.join(entries)}</tbody></table></div><footer>Static HTML and saved crawl data only. This does not measure rankings, live redirects or client-side rendering.</footer></main></body></html>'''


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('build'); p.add_argument('--origin', required=True)
    p.add_argument('--crawl', type=Path, help='Local Advertools crawl JSONL with url and status fields')
    p.add_argument('--baseline', type=Path, help='Prior audit JSON, to gate only on new findings')
    p.add_argument('--json', type=Path, dest='json_output'); p.add_argument('--html', type=Path)
    p.add_argument('--fail-on', choices=('blocker','warning'), default='blocker')
    a = p.parse_args(argv)
    try:
        report = audit(a.build, a.origin, a.crawl)
        active = new_issues(report, json.loads(read_text(a.baseline)) if a.baseline else None)
        blockers = sum(row['severity'] == 'blocker' for row in active)
        failed = bool(active) if a.fail_on == 'warning' else bool(blockers)
        if a.json_output:
            a.json_output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if a.html:
            a.html.write_text(make_html(report, active, not failed, bool(a.baseline)), encoding='utf-8')
        print(f"{'BLOCKED' if failed else 'PASS'} | {report['pages']} HTML pages | {blockers} gate blockers | {len(active) - blockers} gate warnings")
        return 1 if failed else 0
    except (OSError, ValueError, TypeError, KeyError, ElementTree.ParseError) as error:
        p.exit(2, f'Input or report error: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
