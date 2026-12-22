import contextlib, io, json, tempfile, unittest
from pathlib import Path
from xml.sax.saxutils import escape
from sitemap_freshness_qa import declared, entries, main, review

URL='https://sample.test/page'
SEEN='2026-12-22T20:00:00Z'
OLD='2026-12-21T08:00:00Z'
NEW='2026-12-22T10:00:00Z'


def sitemap(rows):
    return '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join(
        '<url><loc>'+escape(url)+'</loc>'+''.join('<lastmod>'+escape(x)+'</lastmod>' for x in dates)+'</url>' for url,dates in rows)+'</urlset>'


def obs(url=URL, first='v1', second='v2'):
    return [{'url':url,'at':OLD,'version':first,'status':200},{'url':url,'at':NEW,'version':second,'status':200}]


def state(date, rows=None):
    return review(sitemap([(URL,[date])]),{'sitemap_observed_at':SEEN,'captures':obs() if rows is None else rows})['pages'][0]['state']


class SitemapTests(unittest.TestCase):
    def test_confirmed_stale_and_compatible_use_offsets(self):
        self.assertEqual(state('2026-12-21T09:00:00+01:00'),'confirmed_stale')
        self.assertEqual(state('2026-12-22T09:00:00+01:00'),'compatible_change_window')
        self.assertEqual(state('2026-12-22T12:00:01+02:00'),'lastmod_after_latest_page_capture')

    def test_precision_is_not_guessed(self):
        self.assertEqual(state('2026-12-21'),'insufficient_lastmod_precision')
        self.assertEqual(state('2026-12-20'),'confirmed_stale')
        self.assertEqual(state('2026-12-21T08:00Z'),'insufficient_lastmod_precision')
        self.assertEqual(state('2026-12-21T09:01+01:00'),'compatible_change_window')
        self.assertEqual(declared('2026-12-21T09:01+01:00')[2],'minute')

    def test_unchanged_capture_failure_and_missing_history(self):
        self.assertEqual(state('2026-12-20T00:00:00Z',obs(second='v1')),'content_unchanged')
        self.assertEqual(state('2026-12-20T00:00:00Z',[]),'latest_capture_unavailable')
        self.assertEqual(state('2026-12-20T00:00:00Z',obs()[1:]),'prior_capture_unavailable')
        failed=obs();failed[-1]['status']=503
        self.assertEqual(state('2026-12-20T00:00:00Z',failed),'latest_capture_unavailable')

    def test_conflicting_capture_and_future_capture_not_silently_used(self):
        rows=obs()+[obs()[1]|{'version':'v3'}]
        self.assertEqual(state('2026-12-21T09:00:00Z',rows),'latest_capture_unavailable')
        rows=obs()[:1]+[obs()[1]|{'at':'2026-12-22T22:00:00Z'}]
        self.assertEqual(state('2026-12-21T09:00:00Z',rows),'prior_capture_unavailable')

    def test_future_bad_missing_duplicate_and_prohibited_xml(self):
        self.assertEqual(state('2026-12-23'),'future_lastmod')
        self.assertEqual(state('2026-12-22T19:00:00'),'invalid_lastmod')
        self.assertEqual(state(''),'missing_lastmod')
        for rows in ([(URL,['2026-12-21','2026-12-21'])],[(URL,['2026-12-21']),(URL,[])]):
            self.assertEqual(review(sitemap(rows),{'sitemap_observed_at':SEEN,'captures':obs()})['counts'],{'ambiguous_lastmod':1})
        for text in ('<!DOCTYPE urlset []><urlset/>','<sitemapindex/>'):
            with self.assertRaises(ValueError):entries(text)

    def test_cli_strict_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);x=p/'map.xml';m=p/'observations.json'
            m.write_text(json.dumps({'sitemap_observed_at':SEEN,'captures':obs()}));x.write_text(sitemap([(URL,['2026-12-20'])]))
            with contextlib.redirect_stdout(io.StringIO()) as f:self.assertEqual(main([str(x),str(m),'--strict']),2)
            self.assertIn('confirmed_stale',f.getvalue())
            x.write_text(sitemap([(URL,['2026-12-21'])]));
            with contextlib.redirect_stdout(io.StringIO()) as f:self.assertEqual(main([str(x),str(m),'--strict']),0)
            self.assertIn('insufficient_lastmod_precision',f.getvalue())
