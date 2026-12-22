# Image Alt Coverage Delta

Compare two sets of saved HTML snapshots by page and template. The tool runs on Scrapy HTML responses but starts no crawler and fetches no URLs. Use a manifest like:

```json
[{"page":"https://catalog.example/chair","template":"product",
  "before":{"status":200,"html":"before.html"},
  "after":{"status":200,"html":"after.html"}}]
```

Supply UTF-8 HTML under the manifest directory. A missing field, a null capture, unreadable or empty HTML, or a saved non-200 status makes the page unknown. Unknown pages are left out of both sides of template totals so capture failure cannot look like deletions. Successful HTML is assumed to represent the intended markup; mislabeled 200 error pages, script-rendered images or incomplete snapshots may skew results.

Counts cover `<img>` attributes: `missing` means no `alt`; `blank` means empty or whitespace-only without an explicit presentation hint; `decorative_hint` means blank with `role="none"`, `role="presentation"`, or `aria-hidden="true"`; `described` only means nonblank. Review hint accuracy, image purpose and text quality manually. This is not a browser accessibility tree or compliance check. CSS backgrounds and alternative `srcset` candidates are outside scope.

Match images within a page using `data-audit-key`, then `id`, then a unique resolved `src` (or `data-src` when `src` is absent). Duplicate keys and unidentifiable images go into an ambiguous-match bucket rather than being guessed. Keep markers stable across captures to track replacement assets. Query strings are preserved. A malformed image URL is counted in page `invalid_asset_urls`, but its `alt` state and other images on that capture remain observable. Use a stable marker to match the affected image; without one it stays unidentifiable. Changing a URL without a marker can look like an introduction/removal. Counts alone can hide individual regressions, so review the page-level changes and newly introduced missing/blank rows.

```sh
python -m pip install -e .
python -m unittest -v test_image_alt_coverage_delta
python test_image_alt_coverage_delta.py --example ./alt-example
python image_alt_coverage_delta.py ./alt-example/manifest.json > ./alt-example/delta.json
```
