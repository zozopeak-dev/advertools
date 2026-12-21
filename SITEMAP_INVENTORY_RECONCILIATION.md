# Sitemap Inventory Reconciliation

Compare an Advertools sitemap export with a saved Advertools crawl. Review coverage by sitemap, repeated membership, and observed redirect targets without running a new crawl or changing a site.

```sh
python sitemap_inventory_reconciliation.py sitemap.csv crawl.jl \
  --origin https://example.com --json inventory.json --html inventory.html
```

Prepare `sitemap.csv` from already saved sitemap results with `loc` (page URL) and `sitemap` (source sitemap URL) columns. The crawl JSONL needs `url` and an integer `status`; preserve `redirect_urls` if present. Advertools writes these prior URLs separated by `@@`. Documented crawl error rows with an `errors` field and no status are classified separately. The script stops on incomplete or malformed sitemap exports, and writes to new paths only.

Pass `--origin` again for additional sites, schemes or ports. URL matching retains paths, query strings and trailing slash, without canonicalizing them. Cross-origin crawl details are not treated as in-scope crawl additions, though the observed final location of an in-scope redirect is shown. Snapshot differences mean:

- A direct 200 is healthy in this capture. A direct 404 or 410 is marked stale. Other HTTP errors, no response, observations with conflicting outcomes and 3xx without a final destination are distinct cases.
- Redirected means the saved crawler recorded the URL as a prior hop. Final target and status are shown. It does not assert that the live redirect still works.
- Not observed means the URL is listed but has no saved crawl evidence. Crawl only means a URL appears in the crawl but not the saved sitemap inventory, including traced redirect hops. Neither implies indexability or deletion.
- A shared URL appears in more than one source sitemap. Repeated rows count extra copies of the same URL in the same source. Advertools may already collapse duplicate raw XML entries within a sitemap, so this report counts only duplicates preserved in the supplied CSV.

## Reproduce the offline test

The command itself needs only Python 3.10+. For the actual Advertools parser demo, install the project in a compatible virtual environment:

```sh
python -m pip install -e .
python -m unittest -v test_sitemap_inventory_reconciliation
python test_sitemap_inventory_reconciliation.py --demo ./sitemap-inventory-demo
```

Open `review.html` and `fixed.html`. The trial passes synthetic XML and HTML to the real sitemap and crawler parsers in memory without web requests. It uses invented URLs from reserved `.invalid` domains.
