# SEO Hreflang Matrix

Audit alternate-language HTML declarations from saved Advertools crawls. Check declarations against the supplied target captures, including multiple regional hosts, with no network calls during the audit. It reports missing self tags, conflicting locales, invalid URL forms, observed non-200 responses, canonical conflicts and incorrect or absent return links. An unobserved URL is a warning, not evidence of a broken live page. A fallback-only `x-default` tag is not a valid substitute for a matching return tag when a language-specific self tag exists. An invalid canonical produces a finding without discarding other pages.

## Capture paired link tags

When producing the crawl, ask Advertools to preserve each complete alternate `<link>` tag rather than joining the default `alt_href` and `alt_hreflang` columns. Those columns are extracted independently and can look aligned even when one tag is missing an attribute. Example for an authorized crawl:

```python
import advertools as adv
adv.crawl(
    ['https://example.com/en/', 'https://example.com/ar/'],
    'locales.jsonl',
    css_selectors={'hreflang_nodes': 'head link[rel~="alternate"][hreflang]'},
)
```

Capture interoperability was tested with Advertools 0.18.0 and Scrapy 2.13.4 in a separate environment. Advertools 0.18.0 failed to emit rows with Scrapy 2.20.0 in the same test. The audit itself has no third-party dependencies and can use existing exports without installing Advertools.

Provide captured target pages from any relevant hosts, including broken status rows if present. All files should use this selector and comparable crawl settings. The audit expects one URL per captured row (no duplicates across files), an HTTP `status` integer, optional `canonical`, and complete `hreflang_nodes` as an Advertools `@@`-joined string or an array of complete node strings. Use the array form if a URL itself contains `@@`. An absent field on a row means no captured tags. This tool checks HTML link elements only, not HTTP `Link` headers or XML sitemap declarations. Locale normalization checks shape and case, not whether the code is in Google's supported ISO list.

```sh
python hreflang_matrix.py locales.jsonl other-host.jsonl \
  --html matrix.html --json matrix.json
python -m unittest -v hreflang_matrix_test.py
python hreflang_matrix_test.py --demo /tmp/hreflang-demo
```

Exit 0 means no blockers, 1 means blockers (or any warning with `--strict`), 2 means invalid input or report errors. HTML row limits do not affect JSON. This is an offline review, not an indexation guarantee. Reports can contain private URLs; keep real crawl reports private. Retains upstream MIT license.

Sources: [Advertools crawl fields](https://advertools.readthedocs.io/en/latest/advertools.spider.html) and [Google guidance on localized versions](https://developers.google.com/search/docs/specialty/international/localized-versions).
