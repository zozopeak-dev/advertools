import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from snippet_source_conflicts import inspect_capture, review


class SnippetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.row = {"url": "https://example.test/museum", "status": 200, "media_type": "text/html; charset=UTF-8", "html": "capture.html"}

    def make(self, head, *, body="", end=True):
        html = "<html><head>" + head + ("</head><body>" + body + "</body></html>" if end else "")
        (self.root / "capture.html").write_text(html, encoding="utf-8")

    def test_unicode_equal_and_body_not_considered(self):
        self.make('<title>Café &amp; musée</title><meta content="Cafe\u0301  &amp; musée" property="OG:TITLE">', body='<meta name="description" content="not in head">')
        result = review({"captures": [self.row]}, self.root)["pages"][0]["fields"]
        self.assertEqual(result["title"]["og"]["decision"], "matches_search")
        self.assertEqual(result["description"]["search"]["decision"], "missing")

    def test_approval_requires_exact_page_channel_and_current_base(self):
        self.make('<title>Search current</title><meta content="Social" name="twitter:title"><meta property="og:title" content="Social">')
        base = {"url": self.row["url"], "field": "title", "channel": "twitter", "search": "Search current", "variant": "Social"}
        fields = review({"captures": [self.row], "variants": [base]}, self.root)["pages"][0]["fields"]
        self.assertEqual(fields["title"]["twitter"]["decision"], "approved_variant")
        self.assertEqual(fields["title"]["og"]["decision"], "unapproved_difference")
        fields = review({"captures": [self.row], "variants": [base | {"search": "Search old"}]}, self.root)["pages"][0]["fields"]
        self.assertEqual(fields["title"]["twitter"]["decision"], "unapproved_difference")

    def test_duplicates_same_safe_conflicting_or_mixed_blank_ambiguous(self):
        self.make('<title>S</title><meta name="description"><meta name="description" content="x">'
                  '<meta property="og:title" content="S"><meta property="og:title" content=" S ">'
                  '<meta name="twitter:title" content="A"><meta name="twitter:title" content="B">')
        f = inspect_capture(self.row, self.root, set())["fields"]
        self.assertEqual(f["title"]["og"], {"kind": "value", "values": ["S"], "tag_count": 2, "decision": "matches_search"})
        self.assertEqual(f["title"]["twitter"]["decision"], "ambiguous")
        self.assertEqual(f["description"]["search"]["decision"], "ambiguous")

    def test_unknown_capture_never_emits_missing_tag_findings(self):
        self.make('<title>Partial response</title>', end=False)
        for extra, reason in (({}, "incomplete_document_head"), ({"status": 503}, "http_503"),
                              ({"media_type": "application/json"}, "unsupported_or_missing_media_type"),
                              ({"html": "absent.html"}, "capture_unreadable"),
                              ({"html": "../elsewhere.html"}, "file_outside_capture_directory")):
            got = inspect_capture(self.row | extra, self.root, set())
            self.assertEqual((got["capture"], got["fields"], got["reason"]), ("unknown", {}, reason))

    def test_blank_baseline_and_manifest_validation(self):
        self.make('<title> </title><meta name="twitter:title" content="Campaign">')
        title = inspect_capture(self.row, self.root, set())["fields"]["title"]
        self.assertEqual(title["search"]["decision"], "blank")
        self.assertEqual(title["twitter"]["decision"], "baseline_unavailable")
        with self.assertRaises(ValueError): review({"captures": [self.row, self.row]}, self.root)
        with self.assertRaises(ValueError): review({"captures": [self.row], "variants": [dict(url="x", field="title", channel="search", search="S", variant="V")]}, self.root)

    def test_inert_nested_templates_do_not_count_or_end_head(self):
        self.make('<title>Live</title><template><title>Prototype</title>'
                  '<template/><meta property="og:title" content="Fake"></template>'
                  '<body><meta name="twitter:description" content="Draft"></template>'
                  '<meta property="og:title" content="Live">')
        got = inspect_capture(self.row, self.root, set())
        self.assertEqual(got['capture'], 'observed')
        self.assertEqual(got['fields']['title']['search']['values'], ['Live'])
        self.assertEqual(got['fields']['title']['og']['tag_count'], 1)
        self.assertEqual(got['fields']['title']['og']['decision'], 'matches_search')
        self.assertEqual(got['fields']['description']['twitter']['decision'], 'missing')

    def test_incomplete_template_does_not_confirm_head(self):
        self.make('<title>Live</title><template><meta name="description" content="Draft">')
        got = inspect_capture(self.row, self.root, set())
        self.assertEqual((got['capture'], got['reason']), ('unknown', 'incomplete_document_head'))

    def test_cli_replay_return_code_and_output(self):
        self.make('<title>S</title><meta property="og:title" content="Off-brand">')
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"captures": [self.row]}), encoding="utf-8")
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('snippet_source_conflicts.py')), str(manifest), '--fail-on-findings'], check=False, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["summary"]["decisions"]["unapproved_difference"], 1)


if __name__ == '__main__':
    unittest.main()
