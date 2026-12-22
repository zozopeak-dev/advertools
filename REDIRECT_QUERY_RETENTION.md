# Redirect Query Retention QA

Compare the query parameters in recorded redirect Locations against the starting URL and a per-case policy. This offline example for Advertools reads JSON; it does not follow or send requests. Obtain observations from your own capture process and enter one record per actual response, in order.

```json
[{"code":"CASE-1","start":"https://shop.example/a?filter=oak&ref=promo",
  "keep":["filter"],"drop":["ref"],
  "hops":[{"status":301,"location":"/b?filter=oak"},{"status":200}]}]
```

`keep` compares exact decoded value multisets at every redirect destination, including repeated and blank values. Order does not matter. Form-query decoding makes `+` equivalent to `%20`; it does not make an encoded literal plus equivalent to a space. `drop` keys must be absent from each destination; unlisted keys are not judged. Relative Locations resolve against the previous URL. An explicit empty query (`?`) clears the previous query, unlike a fragment-only reference. Fragments are ignored, and a repeated normalized URL stops the run. A missing/unusable Location, absent terminal success, or partial capture cannot pass. A verified earlier issue remains a finding even if later responses are missing. A final recorded 2xx without redirects means no hop was compared.

Results show policy-key names and value counts, not URLs or query values. Store captures privately, and use opaque codes. Only use this for declared query semantics; it does not audit order-dependent or byte-exact signed URLs.

```sh
python -m unittest -v test_redirect_query_retention
python test_redirect_query_retention.py --example ./redirect-query-demo
python redirect_query_retention.py ./redirect-query-demo/sample.json
```
