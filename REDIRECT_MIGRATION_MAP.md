# SEO Redirect Migration Map

Check a URL migration plan against **saved** Advertools crawl data. This is an offline comparison and never queries, changes or deploys a site. Provide a CSV with the columns `source,expected` and one absolute HTTP(S) URL pair per row. Include the old URLs as crawl start URLs. A verified landing is HTTP 200 at the expected normalized URL; path case and query strings matter.

```sh
python redirect_migration_map.py plan.csv saved-crawl.jsonl \
  --max-hops 1 --strict --html report.html --json report.json
```

The capture uses `url`, `status` or an `errors` string, and Advertools `redirect_urls`, `redirect_reasons`, and `redirect_times` when present. Scrapy records pre-redirect URLs in order; the response/request `url` is appended as the final observation. An integer `status` means a captured HTTP response, not a live check. Lists also work in place of `@@`-joined fields. Use list form when a URL contains the delimiter. A repeated URL **in the recorded path** prompts loop review; a crawler can stop following redirects without emitting a terminal record or a complete loop. The tool does not infer paths from separate snapshots or treat uncaptured, incomplete, or conflicting observations as verified failures. A direct HTTP 200 is allowed if the plan intentionally expects the source URL itself.

Exit 0 means no blockers; with `--strict` any warnings or unknowns also fail. Exit 1 means QA blocked; exit 2 means malformed input or report errors. The default preferred maximum of one hop is a review setting, not a universal crawl limit. HTML shows at most 100 routes and three observations each; JSON is not truncated at those display limits. Real reports can contain sensitive URLs. Retains upstream MIT license.

```sh
python -m unittest -v redirect_migration_map_test.py
python redirect_migration_map_test.py --demo /tmp/redirect-migration-demo
```

Sources: [Advertools crawl output](https://advertools.readthedocs.io/en/latest/advertools.spider.html) and [Google documentation on URL moves](https://developers.google.com/search/docs/crawling-indexing/site-move-with-url-changes).
