# Redirect Loop Attribution

An offline companion for saved crawl observations. Distinguish a URL inside an observed redirect cycle from a source that merely leads to the cycle. Report missing or contradictory evidence instead of assuming a terminal page or a loop. Nothing is fetched or changed.

```sh
python -m unittest -v test_redirect_loop_attribution
python redirect_loop_attribution.py capture.json --strict
```

```json
{
  "observations": [
    {"url":"https://example.test/old","status":301,"location":"/legacy"},
    {"url":"https://example.test/legacy","status":302,"location":"/old"},
    {"url":"https://example.test/new","status":200}
  ],
  "seeds": ["https://example.test/old"],
  "proposals": [
    {"label":"Try old to new","source":"https://example.test/old","target":"https://example.test/new"}
  ]
}
```

Use one observation per URL for a given capture when possible. Identical observed redirect targets or repeated 2xx responses agree. Different redirect targets or incompatible outcome classes make that URL conflicting. The tool does not choose a winner. It follows saved Location headers for 301, 302, 303, 307 and 308; missing or malformed locations cannot establish an edge. Missing target captures, unavailable responses, conflicting captures and observed 404/410 endpoints stay separate. Without `seeds`, all observed URLs are reviewed. Fragment-only changes do not create separate request URLs. Query strings and order are preserved. An explicit empty query clears the preceding query.

Each explicitly proposed change is simulated independently. It must replace one observed redirect and point to a separately observed 2xx endpoint. A simulation is not a recommendation to change server behavior and never edits or verifies a live rule. Strict mode exits 2 for an observed loop. Capture gaps do not count as proven loops or successful destinations.
