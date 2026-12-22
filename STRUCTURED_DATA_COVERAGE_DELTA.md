# Product-to-Offer Coverage Delta

This offline Advertools example checks a specific Product's direct `offers` relationship across saved HTML. A Product and an unrelated Offer on the same page are not evidence of a relationship. The check accepts an inline typed Offer or a typed Offer with the same literal `@id` as an object reference; it can find the referenced entity in another JSON-LD block. It does not crawl, fetch contexts, expand aliases or IDs, infer schema types, check required rich-result fields, or predict search eligibility.

```sh
pip install scrapy
python -m unittest -v test_structured_data_coverage_delta
python test_structured_data_coverage_delta.py --demo ./schema-captures
python structured_data_coverage_delta.py ./schema-captures/capture.json
```

The manifest is a list of rows with an opaque `code`, exact `product_id`, and `before`/`after` capture objects (`status`, `html_file` relative to the manifest). Missing/non-200 captures are unknown. Malformed JSON-LD makes absent evidence unknown but does not cancel evidence from valid blocks. The report distinguishes retained, gained, confirmed lost, missing on both captures, and unknown evidence. Use private saved captures when the markup includes private information; the report does not echo product IDs or markup values.

For this static profile, Product and Offer names may be bare or have the full `http://schema.org/` or `https://schema.org/` prefix; relationship and graph keys are literal. The profile indexes entities in top-level arrays and `@graph` and nested `offers` objects. It does not interpret custom contexts, `AggregateOffer`, other relationships, JSON-LD expansion, or markup injected after the capture.
