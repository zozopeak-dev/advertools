import json
import sys
import tempfile
import unittest
from pathlib import Path

from language_metadata_consistency import check


def demo(root):
    root.mkdir(parents=True, exist_ok=True)
    rows = [
        ('SHOP-FR', 'en', ['fr-FR'], ['fr-FR'], 200),
        ('GUIDE-BILINGUAL', 'ar', ['ar', 'fr'], ['FR, ar', 'fr'], 200),
        ('HELP-JA', 'ja', ['ja'], None, 200),
        ('STOCK-503', 'en', ['de'], ['en'], 503),
        ('SHOP-FR-CORRECTED', 'fr-FR', ['fr-FR'], ['fr-fr'], 200),
    ]
    manifest = []
    for code, lang, expected, header, status in rows:
        name = f'{code}.html'
        (root/name).write_text(f'<!doctype html><html lang="{lang}"><body>Sample</body></html>', encoding='utf8')
        manifest.append(dict(code=code, expected=expected, status=status, html_file=name, content_language=header))
    (root/'capture.json').write_text(json.dumps(manifest, indent=2), encoding='utf8')
    return manifest


class LanguageMetadataTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.rows = demo(self.root)

    def test_capture_and_correction(self):
        results = [check(row, self.root) for row in self.rows]
        self.assertEqual([r['verdict'] for r in results], ['review', 'consistent','unknown','unknown','consistent'])
        self.assertEqual(results[0]['findings'], ['html_lang_not_expected','html_lang_outside_audience'])

    def test_multilingual_audience(self):
        result = check(self.rows[1], self.root)
        self.assertEqual(result['header'], ['ar','fr'])
        self.assertEqual(result['notes'], ['declared_multilingual_audience'])

    def test_known_absent_header(self):
        result = check(dict(self.rows[2], content_language=[]), self.root)
        self.assertEqual(result['verdict'], 'consistent')
        self.assertEqual(result['notes'], ['optional_header_absent'])

    def test_missing_lang_and_profile(self):
        path = self.root/'doc.html'
        path.write_text('<html><body></body></html>')
        row = dict(self.rows[2], html_file=path.name, content_language=['ja-JP, '])
        result = check(row, self.root)
        self.assertEqual(result['findings'], ['html_lang_missing'])
        self.assertEqual(result['unknowns'], ['header_tag_outside_profile'])
        path.write_text('<html lang="ja-Latn-hepburn"><body></body></html>')
        self.assertEqual(check(row, self.root)['verdict'], 'unknown')

    def test_missing_body_and_manifest_path(self):
        row = dict(self.rows[0], html_file='missing.html')
        self.assertEqual(check(row, self.root)['unknowns'], ['body_unavailable'])
        with self.assertRaises(ValueError):
            check(dict(row, html_file='../other.html'), self.root)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--example':
        demo(Path(sys.argv[2]))
    else:
        unittest.main()
