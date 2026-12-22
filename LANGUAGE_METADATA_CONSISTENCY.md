# Language Metadata Consistency

This offline Advertools example uses Scrapy's HTML parser to compare the root HTML `lang`, captured HTTP `Content-Language`, and an expected locale list per page. It does not crawl, detect language from prose, score SEO, or validate `hreflang`. HTTP `Content-Language` describes the intended audience and can list multiple languages; HTML `lang` sets the document's default language. A bilingual audience can be correct with one default text language.

```sh
pip install scrapy
python -m unittest -v test_language_metadata_consistency
python test_language_metadata_consistency.py --example ./language-captures
python language_metadata_consistency.py ./language-captures/capture.json
```

Each row has an opaque `code`, `expected` language tag list, `status` (final HTTP response), and `html_file` relative to the manifest. Optional `encoding` defaults to `utf-8`. Use `content_language: null` when not captured (or omit it); `[]` means the optional header was confirmed absent; otherwise supply the observed raw field values as a list of strings. The report never needs the live URL.

The local policy compares exact normalized tags, with no language fallback or aliases. The supported profile is a two- or three-letter language (except `und`), an optional script, and an optional region. This is not a registry check; variants, extensions and private-use tags need another review path. Matching normalized audiences may contain multiple tags. Non-2xx captures and missing saved bodies stay unknown. A verified disagreement remains in the report even if another field is unknown. `consistent` means no issue in the checked declarations, not that all page text is written in that language.
