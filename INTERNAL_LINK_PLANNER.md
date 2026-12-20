# Internal Link Planner

An offline Python 3.10+ companion for Advertools crawls. It builds a same-origin graph from a saved crawl, maps reachability from an entry page, and recommends existing reachable pages that may be relevant sources for missing inbound links. It does not contact the site, edit pages, or publish links.

```sh
python internal_link_planner.py crawl.jsonl --entry https://example.com/ \
  --html link-plan.html --json link-plan.json --per-target 3 --limit 40
```

The input is one unique captured response per URL, with `url` and integer `status`. Uses Advertools `links_url` and `links_nofollow` as parallel `@@`-delimited values (or equivalent lists), with `title`, `h1`, optional `canonical`, and observed response `X-Robots-Tag` and `Content-Type` fields (not request headers). To also capture HTML robots directives with Advertools, add `css_selectors={'meta_robots': 'meta[name=robots]::attr(content)', 'meta_googlebot': 'meta[name=googlebot]::attr(content)'}` when crawling. Missing metadata is not proof that a live page is indexable. If link-level directives are present they must align with the captured links. If omitted, the tool cannot account for them. Keep HTTPS vs HTTP, different ports and query-string versions separate. Use a capture that includes both crawl-discovered URLs and known candidate pages from a comparable site inventory; pages absent from the capture cannot be audited.

- **Reachability:** shortest link path from the entry URL among eligible 200 HTML pages, skipping noindex/canonicalized-away pages and observed nofollow edges. Non-HTML is excluded if marked as such in the capture. Off-origin responses are ignored. Redirect edges are not inferred.
- **Opportunities:** no captured inbound links, unreachable from entry (even if linked within an isolated subset), or below the chosen inbound-link threshold. Orphan and unreachable counts overlap by design. Use `--underlinked` to set the maximum inbound count for that label.
- **Suggested sources:** existing reachable pages with overlapping terms in title, H1 or URL. Rarer overlaps get more weight, with small boosts for shared site section and shallower depth. Suggestions exclude sources that already link to that URL, even when the old edge had nofollow. Review context and choose natural link text rather than inserting automatically.

Partial captures can produce false orphan signals. This is a planning model, not a representation of Google's complete crawl or rankings. Individual URLs, link structure and exports may be sensitive; keep real results private. Upstream MIT license retained.

```sh
python -m unittest -v internal_link_planner_test.py
python internal_link_planner_test.py --demo /tmp/link-planner-demo
```

The demo runs on synthetic Advertools-style captures for a small outdoor site. Open `initial.html` and `after-link.html`; the second capture includes a proposed link, while a separate disconnected cluster remains visible. No live links were created. Sources: [Advertools crawl output](https://advertools.readthedocs.io/en/latest/advertools.spider.html) and [Google link guidance](https://developers.google.com/search/docs/crawling-indexing/links-crawlable).
