# SEO Release Audit

An offline, pre-deployment companion to Advertools. Advertools can crawl a deployed site; this command compares the saved crawl with a static build and catches changes before release. It requires Python 3.10+ and only uses the standard library. It does not crawl or make requests.

## Audit a build

```sh
python seo_release_audit.py dist --origin https://example.com \
  --crawl previous-crawl.jsonl --json audit.json --html audit.html
```

The `--crawl` input is optional. Pass an existing Advertools `crawl` output file with a `url` string and integer `status` per JSON line. The audit ignores crawl rows for other origins. A previously healthy URL missing from the new build is flagged so you can review planned redirects instead of accidentally losing the page. Open `audit.html` directly in a browser.

The gate looks for broken same-origin links, missing anchors, canonical conflicts, sitemap URLs without a build page, indexed URLs marked `noindex`, missing and duplicate titles, and indexable pages with no links from other documents. Relative links and canonicals use the document base URL, and invalid bases are flagged without skipping the rest of the page. Check severity, path and explanation in the HTML report. The regular output is machine-readable JSON; use `--fail-on warning` if you want warnings to stop deployment too.

## Gate on regressions

Run the same command with `--baseline previous-audit.json` to fail only on new findings for the same origin. Baseline findings are still listed in HTML. Exit codes: `0` pass, `1` gate failed, `2` bad input or report error. Keep reports outside the build directory, so they do not get counted as pages in another run.

## Try the included release scenarios

```sh
python -m unittest -v seo_release_audit_test.py
python seo_release_audit_test.py --demo /tmp/seo-release-demo
```

The demo creates a healthy baseline, a regression with four blockers, and a corrected build. It uses `trailfield.example` and fabricated crawl results, not a real site. Open `baseline.html`, `regression.html` and `fixed.html` from the demo folder.

Scope: a root-hosted static UTF-8 build, a single uncompressed XML URL sitemap, and a local crawl capture. This does not inspect JavaScript-rendered pages, live redirect status, web-server routing rules, robots.txt rules, or search rankings. Intentional removals and redirects still need release review. Do not treat a passing audit as evidence that a live site is indexed.

This fork retains the upstream MIT license.
