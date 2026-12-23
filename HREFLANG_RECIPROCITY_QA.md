# Hreflang Reciprocity QA

Compare HTML `<head>` alternate annotations in a manifest of saved UTF-8 snapshots. No live network calls. Uncaptured alternates and missing head evidence are distinct from a missing return link in an inspected capture. Locale conflicts stay separate from consistent return links. The program recognizes the shape of basic language, optional script and region labels, plus `x-default`; it does not validate membership in language, script or region registries. It checks HTML only, not HTTP headers or XML sitemaps, redirects, canonical selection, JavaScript or indexing.

```json
{"snapshots":[{"url":"https://fixture.test/en","html":"en.html"},{"url":"https://fixture.test/fr","html":"fr.html"}]}
```

```sh
python hreflang_reciprocity_qa.py manifest.json --strict
python -m unittest -v test_hreflang_reciprocity_qa
```

Strict exit 2 means observed findings; 3 means no confirmed issue but incomplete evidence; 0 means no findings in the snapshots inspected. An exact self label is required to evaluate returns under that label. This is not a whole-site coverage check.

Reference: [Google Search Central, localized versions](https://developers.google.com/search/docs/specialty/international/localized-versions).
