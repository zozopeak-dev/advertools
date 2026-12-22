# Snippet source conflicts

Review declared search, Open Graph and Twitter/X title/description from saved UTF-8 HTML captures. This is an offline QA companion for crawl exports. It does not fetch anything or predict a Google, social or messaging preview. The tool checks each captured declaration on its own: it never assumes an absent Twitter/X tag renders blank or that a platform will use an Open Graph fallback.

```sh
python -m unittest -v test_snippet_source_conflicts
python snippet_source_conflicts.py manifest.json --fail-on-findings
```

Example manifest (HTML paths are relative to the manifest and must stay within that folder):

```json
{
  "captures": [
    {"url":"https://example.test/museum","status":200,"media_type":"text/html","html":"museum.html"},
    {"url":"https://example.test/unavailable","status":503}
  ],
  "variants": [
    {"url":"https://example.test/museum","field":"title","channel":"twitter","search":"Museum hours","variant":"Weekend at the museum"}
  ]
}
```

A variant must match the exact URL, field, channel, current baseline and intended social title or description. Canonical Unicode equivalents and whitespace normalize; casing and punctuation are not ignored. Repeated identical declarations count as repeats, whereas non-identical copies or a blank mixed with a value are ambiguous. A missing or blank search baseline prevents evaluation of social differences. Capture failures (non-200, wrong media type, unreadable HTML, no explicit head, partial head) are separate unknowns, not missing declarations. This strict capture format intentionally does not infer missing `head` markup.

`--fail-on-findings` exits 2 for ambiguity or an unapproved difference. Missing, blank and unknown states remain visible but do not set that exit code. Invalid manifests also exit 2, with diagnostics on standard error instead of a JSON report.

Head declarations inside inert `<template>` content (including nested templates) are excluded. An unclosed template does not count as evidence that the active document head was complete.
