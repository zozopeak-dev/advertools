# Internal Anchor Coverage

Audit links to fragments in saved, UTF-8 HTML. The tool reads local files only, never sends network requests, and leaves the originals unchanged.

```json
{"snapshots":[{"url":"https://fixture.test/start","html":"start.html"},{"url":"https://fixture.test/docs","html":"docs.html"}]}
```

```sh
python internal_anchor_coverage.py manifest.json --strict
python -m unittest -v test_internal_anchor_coverage
```

Same-origin means the scheme, host and effective port agree. Queries remain part of the page identity. Matching is case-sensitive; UTF-8 percent-encoded fragment names are decoded once. Legacy `a name` applies when no exact ID was found. Duplicate IDs, missing targets and unavailable captures are separate. Cross-origin links, including those resolved under an external base, are not audited. IDs or links created by scripts, redirected pages, text fragments and full browser URL parsing are outside scope. Strict returns 2 for observed findings, 3 for incomplete evidence without findings, and 0 for no findings in the supplied captures, never as a claim about the live site.
