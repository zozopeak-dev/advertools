# Internal Link Attrition

Compare saved HTML from the same set of source URLs. The example parses `<a href>` with Scrapy in memory and starts no crawl. The JSON manifest is an array such as:

```json
[{"page":"https://store.example/",
  "before":{"status":200,"html":"before.html"},
  "after":{"status":200,"html":"after.html"}}]
```

Use a single exact HTTP(S) origin; captures must be readable, nonempty UTF-8 documents under the manifest directory with recorded status 200. Relative links honor the document base. The audit drops URL fragments, ignores self and cross-origin links, deduplicates destinations per source, and retains query strings and path spelling. It observes anchors, including nofollow anchors; it does not assess crawl equity, rendered JavaScript links or index status.

Missing capture sides are unknown, not empty. A verified loss is a link disappearing from a paired source capture. A target can be reported as `lost_all_in_cohort` only if a past link was observed, no current one is found, and all current source captures are usable. With any unknown current sources, `zero_unverified` is used instead. These are cohort statements only. Include all relevant sources and check for mislabeled captures before treating a finding as site-wide. Reports can contain private URLs and query values.

```sh
python -m pip install -e .
python -m unittest -v test_internal_link_attrition
python test_internal_link_attrition.py --example ./link-example
python internal_link_attrition.py ./link-example/partial.json
python internal_link_attrition.py ./link-example/complete.json
```
