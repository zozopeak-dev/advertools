# Search Console Opportunity Triage

An offline Python 3.10+ companion for Advertools workflows. Compare two local Search Console Performance exports and get a shortlist of rows worth investigating without uploading the site's data or granting API access.

Export the same **Queries** or **Pages** table for two equal-length periods. Use the same property, search type, dimensions and filters. Use UTF-8, comma-separated, English column headers. The tool takes `Top queries` / `Queries` or `Top pages` / `Pages`, and `Clicks`, `Impressions`, `Position`. It calculates CTR directly from counts instead of trusting the rounded display column.

```sh
python search_console_triage.py earlier.csv recent.csv \
  --earlier-label 'Earlier 28 days' --recent-label 'Recent 28 days' \
  --html opportunities.html --json opportunities.json
```

- Matched rows: clicks, impressions, CTR change in percentage points and average position delta. Matched CTR is total matched clicks divided by total matched impressions.
- Click losses: split the observed change into an exposure (impressions) term and a CTR term using symmetric averages. These terms are descriptive arithmetic, not evidence of a cause or a forecast.
- Shortlist: identifies visibility losses, CTR losses and CTR deterioration masked by higher impressions. Review the suggested check before editing anything. Both periods need at least 200 impressions by default. Use `--min-impressions`, `--min-click-loss`, `--ctr-watch-pp` and `--limit` to tune review priority.
- Coverage: earlier-only and recent-only rows show separately and never turn into a fabricated zero. Google can truncate exports to 1,000 rows and omit some rare queries; matched results are not site-wide totals. The tool cannot verify the periods or filters you chose from a table-only CSV.

Open `opportunities.html` in a browser. Exit code 2 means an input/report error; it rejects different dimensions, duplicate keys, inconsistent counts, or attempts to overwrite an input. Exit code 0 means the analysis ran, even if a decline needs review.

```sh
python -m unittest -v search_console_triage_test.py
python search_console_triage_test.py --demo /tmp/search-console-demo
```

The demo generates invented page and query exports and their actual analysis reports. No Google account, clips or customer data are used. Keep real exports and reports private.

Sources: [Exporting Search Console reports](https://support.google.com/webmasters/answer/12919797?hl=en), [Performance report dimensions and omitted data](https://support.google.com/webmasters/answer/17011259?hl=en). Upstream MIT license retained.
