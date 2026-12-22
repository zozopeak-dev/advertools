# Sitemap Freshness QA

Compare `<lastmod>` in one saved XML sitemap `urlset` with the two latest observations of each URL at or before the sitemap capture time. This is offline QA. It makes no page requests, does not write sitemaps, and does not claim what a search engine indexed. An observation needs a 2xx status and an opaque version label derived consistently from the captured content. Equal labels are treated as unchanged between captures, not as proof of no intermediate edits.

```sh
python -m unittest -v test_sitemap_freshness_qa
python sitemap_freshness_qa.py sitemap.xml observations.json --strict
```

The saved observations JSON has `sitemap_observed_at` (ISO timestamp with offset) and `captures` (objects with `url`, `at`, `status`, `version`). Match URLs as written. A failed latest or prior capture stays unknown, and contradictory same-time versions do not resolve by input order. XML indexes are not expanded. DTDs and entity declarations are rejected.

A confirmed content change falls after the old observation and at or before the new one. A declaration entirely before that window is stale; one inside is compatible, not proven correct. Date-only values cover the full UTC day in this model; minute values cover the full minute. If that range straddles an observation, the result reports insufficient precision. A date after the newest observed page version (but not after the sitemap capture) is unverified; a range wholly after the sitemap capture is future. `--strict` exits 2 for confirmed stale, future, invalid or ambiguous declarations. Unknown and missing states stay visible but don't cause strict failure.
