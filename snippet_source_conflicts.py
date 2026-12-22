"""Review saved search/social snippet declarations without fetching web pages."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path
import unicodedata

CHANNELS = ("search", "og", "twitter")
FIELDS = ("title", "description")
META = {
    "description": ("search", "description"),
    "og:title": ("og", "title"), "og:description": ("og", "description"),
    "twitter:title": ("twitter", "title"), "twitter:description": ("twitter", "description"),
}


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


class Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_head = False
        self.head_seen = False
        self.head_closed = False
        self.template_depth = 0
        self.title: list[str] | None = None
        self.values: dict[tuple[str, str], list[str]] = defaultdict(list)

    def handle_starttag(self, tag, attrs):
        if tag == "template" and self.in_head:
            self.template_depth += 1
            return
        if self.template_depth:
            return
        if tag == "head":
            self.head_seen = self.in_head = True
        if tag == "body":
            self.handle_endtag("head")
        if not self.in_head:
            return
        if tag == "title":
            self.handle_endtag("title")
            self.title = []
        elif tag == "meta":
            attributes = dict(attrs)
            keys = {(attributes.get(name) or "").strip().lower() for name in ("name", "property")}
            for key in sorted(keys & META.keys()):
                self.values[META[key]].append(attributes.get("content") or "")

    def handle_startendtag(self, tag, attrs):
        if tag == "template":  # HTML templates are not void elements.
            self.handle_starttag(tag, attrs)
        else:
            super().handle_startendtag(tag, attrs)

    def handle_endtag(self, tag):
        if self.template_depth:
            if tag == "template":
                self.template_depth -= 1
            return
        if tag in {"title", "head"} and self.title is not None:
            self.values[("search", "title")].append("".join(self.title))
            self.title = None
        if tag == "head" and self.in_head:
            self.in_head = False
            self.head_closed = True

    def handle_data(self, data):
        if self.title is not None and not self.template_depth:
            self.title.append(data)


def describe(values: list[str]) -> dict:
    nonempty = sorted({v for item in values if (v := normalized(item))})
    if not values:
        return {"kind": "missing", "values": [], "tag_count": 0}
    if not nonempty:
        return {"kind": "blank", "values": [], "tag_count": len(values)}
    if len(nonempty) > 1 or any(not normalized(item) for item in values):
        return {"kind": "ambiguous", "values": nonempty, "tag_count": len(values)}
    return {"kind": "value", "values": nonempty, "tag_count": len(values)}


def inspect_capture(row: dict, root: Path, approved: dict) -> dict:
    url = row["url"]
    result = {"url": url, "capture": "unknown", "reason": None, "fields": {}}
    status = row.get("status")
    if type(status) is not int or status != 200:
        result["reason"] = "no_successful_capture" if status is None else f"http_{status}"
        return result
    media = row.get("media_type")
    if not isinstance(media, str) or media.split(";", 1)[0].strip().lower() != "text/html":
        result["reason"] = "unsupported_or_missing_media_type"
        return result
    file = row.get("html")
    if not isinstance(file, str) or not file:
        result["reason"] = "no_capture_file"
        return result
    path = (root / file).resolve()
    if not path.is_relative_to(root.resolve()):
        result["reason"] = "file_outside_capture_directory"
        return result
    try:
        doc = Document()
        doc.feed(path.read_text(encoding="utf-8-sig"))
        doc.close()
    except (OSError, UnicodeError, ValueError):
        result["reason"] = "capture_unreadable"
        return result
    if not doc.head_seen:
        result["reason"] = "no_document_head"
        return result
    if not doc.head_closed:
        result["reason"] = "incomplete_document_head"
        return result
    result["capture"] = "observed"
    for f in FIELDS:
        cells = {c: describe(doc.values[(c, f)]) for c in CHANNELS}
        baseline = cells["search"]
        baseline["decision"] = baseline["kind"]
        for channel in CHANNELS[1:]:
            cell = cells[channel]
            if cell["kind"] != "value":
                decision = cell["kind"]
            elif baseline["kind"] != "value":
                decision = "baseline_unavailable"
            elif cell["values"] == baseline["values"]:
                decision = "matches_search"
            elif (url, f, channel, baseline["values"][0], cell["values"][0]) in approved:
                decision = "approved_variant"
            else:
                decision = "unapproved_difference"
            cell["decision"] = decision
        result["fields"][f] = cells
    return result


def review(manifest: dict, root: Path) -> dict:
    approved = set()
    for item in manifest.get("variants", []):
        field = item["field"]
        channel = item["channel"]
        baseline, variant = normalized(item["search"]), normalized(item["variant"])
        if field not in FIELDS or channel not in CHANNELS[1:] or not baseline or not variant or baseline == variant:
            raise ValueError("each variant must bind a changed, non-empty value to a supported social field")
        approved.add((item["url"], field, channel, baseline, variant))
    rows = manifest["captures"]
    if len({row["url"] for row in rows}) != len(rows):
        raise ValueError("each URL must have one captured result in a manifest")
    pages = [inspect_capture(row, root, approved) for row in sorted(rows, key=lambda row: row["url"])]
    counts = Counter(cell["decision"] for page in pages for fields in page["fields"].values() for cell in fields.values())
    unknown = sum(page["capture"] == "unknown" for page in pages)
    return {"pages": pages, "summary": {"observed": len(pages)-unknown, "unknown": unknown, "decisions": dict(sorted(counts.items()))}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--fail-on-findings", action="store_true", help="exit 2 for ambiguous or unapproved values; unknown remains separate")
    args = parser.parse_args()
    try:
        data = review(json.loads(args.manifest.read_text(encoding="utf-8")), args.manifest.resolve().parent)
    except (OSError, UnicodeError, AttributeError, KeyError, TypeError, ValueError) as err:
        parser.error(f"invalid manifest: {err}")
    print(json.dumps(data, indent=2, ensure_ascii=False))
    counts = data["summary"]["decisions"]
    return 2 if args.fail_on_findings and any(counts.get(d) for d in ("ambiguous", "unapproved_difference")) else 0


if __name__ == "__main__":
    raise SystemExit(main())
