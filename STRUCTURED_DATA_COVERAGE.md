# SEO Structured Data Coverage

Offline release check for selected JSON-LD types and properties in saved Advertools crawls. It compares the same URLs across a baseline and a current export, groups results by the baseline template, and reports confirmed losses separately from pages whose data could not be compared. It does not guarantee indexing, validate Schema.org contexts or predict Google rich results.

## Capture

Request complete inline JSON-LD script elements, not the crawler's flattened `jsonld_*` columns. Use the same URLs, selector and scope for both exports:

```python
import advertools as adv
adv.crawl(
    ['https://example.com/gear/boots', 'https://example.com/guide/boots'],
    'baseline.jsonl',
    css_selectors={'schema_nodes': 'script[type="application/ld+json"]:not([src])'},
)
```

Required per row: absolute `url` and integer HTTP `status`. `schema_nodes` can be the crawler's joined `<script>` markup or an array of raw JSON strings. Set `schema_nodes: []` on every row where the capture process confirmed that no matching scripts were present. If the field is omitted, the audit treats the row as uncaptured, not as proof of absence. If your export drops empty fields, populate empty arrays only for rows whose capture you independently verified. A `template` label is optional; otherwise the first path segment is used. The audit uses top-level objects, arrays and `@graph`, not arbitrary nested typed entities. It recognizes short type names and full Schema.org type URLs without resolving remote contexts.

Rules JSON example: `{"Product":["name","offers.price"],"Article":["headline","author.name"]}`. Dotted properties work through arrays. A complete result means one object of that type includes all monitored properties with nonempty values; their types and real-world accuracy are not validated. `0` and `false` count as observable values. A type lost, formerly covered field lost, or fields fragmented across separate objects can block a release. Pages with an omitted capture field, invalid scripts or non-200 status on either side are excluded from that comparison, not marked as losses. Counts of script errors include unmatched URLs, but unmatched URLs do not enter the coverage comparison.

```sh
python structured_data_coverage.py baseline.jsonl current.jsonl rules.json \
  --html schema-report.html --json schema-report.json --strict
python -m unittest -v structured_data_coverage_test.py
python structured_data_coverage_test.py --demo /tmp/schema-coverage-demo
```

Exit 0: no observed losses; 1: observed losses, or with `--strict`, unknown matched pairs/no comparable pairs; 2: invalid input or report error. Use `--strict` for a release gate. The audit needs Python 3.10+ only; the capture integration was tested separately with Advertools 0.18.0 and Scrapy 2.13.4. Use private storage for real reports. Upstream MIT retained.

Sources: [Advertools capture docs](https://advertools.readthedocs.io/en/latest/advertools.spider.html) and [Google's structured data guidance](https://developers.google.com/search/docs/appearance/structured-data/sd-policies).
