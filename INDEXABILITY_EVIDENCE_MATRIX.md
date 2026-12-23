# Indexability Evidence Matrix

Compare crawl-control declarations in saved responses. This reads local files only and never reports whether a search engine actually indexed a page. It does not evaluate robots.txt, canonicals, rendering, HTTP cache inheritance, competing URLs or platform-specific indexing decisions. No requests are sent.

```sh
python -m unittest -v test_indexability_evidence_matrix
python indexability_evidence_matrix.py saved.json --agent googlebot --strict
```

`captures` rows have `url`, numeric `status`, `media_type`, `headers_complete`, `x_robots_tag` (an array of individual field values), and `html` (optional relative path to saved UTF-8 HTML in the manifest directory). Use `headers_complete: true` only when all response fields were saved. Headers support a per-field crawler prefix; combine comma-separated rules and use a separate field for another scope. The crawler identifier matches literally. A known `noindex` or `none` wins over `all` or a neutral declaration for this audit. Time-based declarations are not evaluated. Head-only static HTML rules are inspected; script-rendered rules, XHTML, and incomplete or unparseable heads are not cleared. Non-200 statuses are classified separately and not assumed indexable. `--strict` flags observed `noindex` with exit 2; unknown and redirects stay explicit rather than being counted as passes.

Background: [Google Search Central robots meta and X-Robots-Tag documentation](https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag). This is a deliberately narrower evidence audit, not a replica of a search crawler.

Malformed HTML with duplicate meta attributes follows the HTML tokenizer's first-occurrence rule for `name` and `content`; later duplicates do not replace the effective value. This is limited to saved HTML evidence, not a crawler or DOM simulation.
