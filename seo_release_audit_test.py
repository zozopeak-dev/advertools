"""Generate illustrative local builds with --demo DIR, or run unittest normally."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from seo_release_audit import audit, main, make_html, new_issues

ORIGIN = 'https://trailfield.example'

def page(root, url, title, links='', *, canonical=None, noindex=False):
    name = url.lstrip('/') + ('index.html' if url.endswith('/') else '')
    destination = root / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    robots = '<meta name="robots" content="noindex">' if noindex else ''
    destination.write_text(f'<html><head><title>{title}</title><link rel="canonical" href="{ORIGIN}{canonical or url}">{robots}</head><body>{links}</body></html>', encoding='utf8')


def fixture(parent, label, *, broken=False, baseline=False):
    root = parent / label
    root.mkdir(parents=True, exist_ok=True)
    page(root, '/', 'Trailfield | Outdoor equipment', '<a href="/guides/#boots">Trail guide</a><a href="/returns/">Returns</a>')
    links = '<a href="/returns/">Returns</a><h2 id="boots">Boot care</h2>'
    if broken:
        links += '<a href="/shipping/">Shipping</a>'
    page(root, '/guides/', 'Trailfield | Boot care guide', links)
    page(root, '/returns/', 'Trailfield | Returns and exchanges', '<a href="/">Home</a>',
         canonical='/guides/' if broken else None, noindex=broken)
    if not broken:
        page(root, '/shipping/', 'Trailfield | Shipping', '<a href="/">Home</a>')
        (root / 'guides/index.html').write_text((root / 'guides/index.html').read_text(encoding='utf8').replace('<h2 id=', '<a href="/shipping/">Shipping</a><h2 id='), encoding='utf8')
    if baseline:
        page(root, '/old/', 'Trailfield | Old promo', '<a href="/">Home</a>', noindex=True)
    paths = ['/', '/guides/', '/returns/'] + ([] if broken else ['/shipping/'])
    (root / 'sitemap.xml').write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join(f'<url><loc>{ORIGIN}{url}</loc></url>' for url in paths) + '</urlset>',encoding='utf8')
    return root


def demo(parent):
    parent.mkdir(parents=True, exist_ok=True)
    before = fixture(parent,'build-baseline',baseline=True)
    broken = fixture(parent,'build-regression',broken=True)
    fixed = fixture(parent,'build-fixed')
    capture = parent / 'crawl.jsonl'
    capture.write_text(''.join(json.dumps({'url':ORIGIN + url,'status':200})+'\n' for url in ['/', '/guides/', '/returns/', '/shipping/']), encoding='utf8')
    results = []
    for root, output in [(before,'baseline'),(broken,'regression'),(fixed,'fixed')]:
        cmd = [str(root),'--origin',ORIGIN,'--crawl',str(capture),'--json',str(parent / f'{output}.json'),'--html',str(parent / f'{output}.html')]
        if output != 'baseline':
            cmd += ['--baseline',str(parent / 'baseline.json')]
        results.append(main(cmd))
    assert results == [0,1,0], results
    return results


class ReleaseAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_realistic_release_fails_then_passes(self):
        self.assertEqual(demo(self.root), [0,1,0])
        reg = json.loads((self.root/'regression.json').read_text())
        self.assertEqual(reg['crawl_rows'], 4)
        self.assertEqual({row['code'] for row in reg['issues']}, {'broken-link','canonical-sitemap-conflict','crawl-url-removed','sitemap-noindex'})
        self.assertIn('>BLOCKED<', (self.root/'regression.html').read_text())
        self.assertIn('>PASS<', (self.root/'fixed.html').read_text())

    def test_detects_missing_fragment_and_duplicate_title(self):
        root = fixture(self.root,'build')
        page(root,'/one/','Duplicate','<a href="/#nonexistent">Missing section</a>')
        page(root,'/two/','  Duplicate ')
        found = audit(root, ORIGIN)['issues']
        self.assertEqual(sum(i['code']=='duplicate-title' for i in found),2)
        self.assertEqual(sum(i['code']=='broken-fragment' for i in found),1)

    def test_orphans_and_aliases(self):
        root = fixture(self.root,'build')
        page(root,'/orphan/','Orphan report','<a href="/orphan/">Self</a>')
        old = (root/'sitemap.xml').read_text().replace('/guides/</loc>','/guides/index.html</loc>')
        (root/'sitemap.xml').write_text(old)
        found = audit(root, ORIGIN)['issues']
        self.assertTrue(any(i['code']=='no-internal-inbound' and i['page']=='/orphan/' for i in found))
        self.assertTrue(any(i['code']=='sitemap-alias' for i in found))

    def test_baseline_withholds_existing_issue_only(self):
        root = fixture(self.root,'build')
        page(root,'/orphan/','Orphan')
        previous = audit(root,ORIGIN)
        self.assertEqual(new_issues(audit(root,ORIGIN),previous),[])
        page(root,'/orphan/','Orphan','<a href="/missing/">New broken link</a>')
        self.assertEqual([i['code'] for i in new_issues(audit(root,ORIGIN),previous)],['broken-link'])
        with self.assertRaises(ValueError):
            new_issues(previous, {**previous,'origin':'https://different.example'})

    def test_report_escapes_embedded_html(self):
        root = fixture(self.root,'build')
        page(root,'/a/','&lt;img src=x onerror=alert(1)&gt;')
        page(root,'/b/','&lt;img src=x onerror=alert(1)&gt;')
        report = audit(root,ORIGIN)
        html = make_html(report,report['issues'],True,False)
        self.assertNotIn('<img src=x',html)
        self.assertIn('&lt;img src=x',html)

    def test_rejects_xml_doctype_and_invalid_crawl_rows(self):
        root = fixture(self.root,'build')
        path = root/'sitemap.xml'
        path.write_text('<!DOCTYPE urlset SYSTEM "https://example.invalid/x"><urlset/>')
        with self.assertRaisesRegex(ValueError,'DTD'):
            audit(root,ORIGIN)
        path.unlink()
        crawl = self.root/'bad.jsonl'; crawl.write_text('{"url":"https://example.invalid/","status":true}\n')
        with self.assertRaisesRegex(ValueError,'integer status'):
            audit(root,ORIGIN,crawl)

    def test_relative_canonical_uses_document_base(self):
        root = fixture(self.root,'build')
        doc = root/'guides/index.html'
        doc.write_text(doc.read_text().replace('<head>', '<head><base href="/returns/">').replace(ORIGIN+'/guides/', './'))
        found = audit(root,ORIGIN)['issues']
        self.assertTrue(any(i['code']=='canonical-sitemap-conflict' and i['page']=='/guides/' and '/returns/' in i['detail'] for i in found))

    def test_invalid_base_keeps_other_checks_running(self):
        root = fixture(self.root,'build')
        doc = root/'guides/index.html'
        doc.write_text(doc.read_text().replace('<head>', '<head><base href="https://[">').replace('</body>', '<a href="./missing.html">Missing</a></body>'))
        found = audit(root,ORIGIN)['issues']
        self.assertTrue(any(i['code']=='invalid-base' for i in found))
        self.assertTrue(any(i['code']=='broken-link' and '/guides/missing.html' in i['detail'] for i in found))

    def test_rejects_symlink_outside_build(self):
        root = fixture(self.root,'build')
        outside = self.root/'outside.html'; outside.write_text('<title>outside</title>')
        (root/'outside.html').symlink_to(outside)
        with self.assertRaisesRegex(ValueError,'outside the build'):
            audit(root,ORIGIN)


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--demo', type=Path)
    args = p.parse_args()
    if args.demo:
        demo(args.demo)
    else:
        unittest.main(argv=['seo_release_audit_test.py'])
