# Canonical Cluster Review

Inspect declared HTML canonicals from a saved Advertools crawl. The review distinguishes direct consolidation, chains, loops, multiple declarations, missing or invalid values, and targets that were unavailable or absent from the capture. It makes no requests and does not tell you which canonical a search engine selected.

```sh
python canonical_cluster_review.py crawl.jl --plan intended.json \
  --json canonical-review.json --html canonical-review.html
```

Use Advertools JSON Lines with one row per `url`, integer `status` and the `canonical` value where captured. The crawl joins multiple values with `@@`; more than one declaration is reported even when the list contains repeated or blank values. A relative href needs an optional `document_base` containing the actual absolute effective document base saved by the caller. Without it, the script does not guess a resolved URL. URL matching retains query, path, and case; repeated source URLs stop the audit rather than causing a guessed outcome. Only a captured HTTP 200 self-canonical page anchors a confirmed cluster.

The optional JSON plan is a plain map of absolute source URLs to intended canonical URLs. Plan matches via chains are reported separately from direct matches. A planned target that is missing, non-200, or caught in a loop stays unverified. Use new output paths and open the HTML locally.

## Reproduce the offline trial

```sh
python -m pip install -e .
python -m unittest -v test_canonical_cluster_review
python test_canonical_cluster_review.py --demo ./canonical-cluster-demo
```

The demo sends synthetic HTML through the actual Advertools parser in memory, then audits the saved responses. The initial report finds a chain, a two-page loop, multiple declarations, an unavailable target and one target outside the capture. The corrected report preserves the intentional consolidation and the unobserved target, rather than pretending the target was verified.
