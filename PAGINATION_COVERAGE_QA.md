# Pagination Coverage QA

Compare known next-page links with an ordered page inventory. This offline Advertools example parses saved HTML using Scrapy without sending any network request. It considers `<a>` or `<link>` with `rel="next"`, or an explicit `data-pagination-next` attribute. The order is supplied by the operator, not inferred from query parameters. It does not evaluate JS pagination, all links a visitor could follow, or search engine indexing.

```json
{"chairs":[
  {"url":"https://shop.example/chairs", "status":200, "html":"chairs.html"},
  {"url":"https://shop.example/chairs?page=2", "status":503}
]}
```

Include one category inventory per key, first page first. Capture files must be UTF-8 under the manifest folder. Only saved status 200 with readable nonempty HTML counts as observed. Relative links are resolved in the context of the page and any `<base>`, fragments removed, and query strings retained. URLs in the inventory must use the exact resulting spelling. `repeated_target` just counts repeated markers (e.g. two identical top/bottom links); review whether it is intentional. Self, backward, outside-plan and skipped links are separate findings. Invalid or non-web next targets are counted as `invalid_next_target` without discarding valid links from the same page.

`orphan_in_capture` means there was no path in this explicit next-link graph from the entry. If any reached page lacks a usable capture, unreached pages instead have `reachability_unknown` because a missing outgoing edge could connect them. A page can be reached by a link even if its own capture is unknown.

```sh
python -m pip install -e .
python -m unittest -v test_pagination_coverage_qa
python test_pagination_coverage_qa.py --example ./pagination-example
python pagination_coverage_qa.py ./pagination-example/before.json
python pagination_coverage_qa.py ./pagination-example/after.json
python pagination_coverage_qa.py ./pagination-example/verified.json
```
