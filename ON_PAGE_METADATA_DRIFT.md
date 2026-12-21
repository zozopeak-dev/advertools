# On-Page Metadata Drift

Compare two saved Advertools crawl exports without recrawling a site. The review separates changed titles, meta descriptions and H1s from missing/multiple tags, duplicate text groups, non-200 observations, crawl coverage differences and deliberate exclusions.

## Review two saved crawls

Each input is JSON Lines with one row per URL. Capture `url`, `status`, `title`, `meta_desc` and `h1`; status must be an integer. A missing tag can be absent or null, as in Advertools output. Only HTTP 200 rows take part in matched-field drift. Discovery differences mean present in only one export, not removed from or added to a live site.

```sh
python on_page_metadata_drift.py baseline.jl current.jl \
  --config review.json --json issues.json --html review.html
```

Both output paths must be new. Open the HTML locally. The CLI is standard-library only; the tests and trial below also use Advertools and Scrapy.

Optional `review.json`:

```json
{
  "templates": {"/products": "Product", "/products/seasonal": "Seasonal"},
  "exclude": {"https://fixture.invalid/products/preview": "Editorial draft"}
}
```

The longest complete path prefix wins. Unmatched URLs use `other`. Exclusions apply to the exact URL in both exports, including query if present; unknown exclusion URLs and repeated URL rows stop the comparison to prevent silent misgrouping. Matching does not discard query strings or merge trailing-slash variants. Metadata drift comparison preserves case but ignores whitespace and equivalent Unicode composition. Duplicate comparison ignores case and groups within each field only. Only single, nonempty values enter duplicate groups; Advertools' `@@` delimiter marks multi-tag cases. A blank position alongside a populated tag remains visible as `[blank]`; all-blank fields are still classified as missing. A wholly unobserved field is called out so an incomplete crawl capture is not mistaken for a site-wide regression.

## Reproduce the offline trial

```sh
python -m pip install -e .
python -m unittest -v test_on_page_metadata_drift
python test_on_page_metadata_drift.py --demo ./metadata-drift-demo
```

The demo passes synthetic HTML to the actual Advertools spider parser as in-memory Scrapy responses, saves its fields, then runs the CLI. It makes no web requests. Compare `current.html` with `repaired.html`. The duplicate outlet title, blank description, extra H1 and 503 are fixed in the second run; the intentional shipping wording change remains.
