"""Compare declared locale metadata from saved HTML and captured HTTP headers."""
import argparse
import json
import re
from pathlib import Path

from scrapy.http import HtmlResponse

# A comparison profile, not a BCP 47 validator: language, optional script/region.
PROFILE = re.compile(r'[a-z]{2,3}(?:-[a-z]{4})?(?:-(?:[a-z]{2}|[0-9]{3}))?', re.ASCII)


def tags(items):
    normalized = [item.strip().lower() for item in items]
    return sorted(set(normalized)) if normalized and all(PROFILE.fullmatch(t) and t != 'und' for t in normalized) else None


def check(row, root):
    expected = tags(row['expected'])
    if not expected:
        raise ValueError('Expected at least one supported locale tag')
    result = {'code': row['code'], 'expected': expected, 'html': None, 'header': None,
              'findings': [], 'unknowns': [], 'notes': []}
    findings, unknowns, notes = (result[key] for key in ('findings', 'unknowns', 'notes'))
    status = row.get('status')
    path = row.get('html_file')
    if not isinstance(status, int) or not 200 <= status <= 299 or not path:
        unknowns.append('body_unavailable')
        return dict(result, verdict='unknown')
    saved = (root / path).resolve()
    if not saved.is_relative_to(root.resolve()):
        raise ValueError('HTML path must stay inside the manifest directory')
    try:
        response = HtmlResponse(url='https://offline.invalid/', body=saved.read_bytes(), encoding=row.get('encoding','utf-8'))
    except FileNotFoundError:
        unknowns.append('body_unavailable')
        return dict(result, verdict='unknown')
    html = response.xpath('/html/@lang').get()
    declared = tags([html]) if html is not None else None
    result['html'] = declared[0] if declared else None
    if html is None or not html.strip():
        findings.append('html_lang_missing')
    elif not declared:
        unknowns.append('html_tag_outside_profile')
    elif declared[0] not in expected:
        findings.append('html_lang_not_expected')
    lines = row.get('content_language')
    if lines is None:
        unknowns.append('header_not_captured')
    elif lines == []:
        notes.append('optional_header_absent')
    else:
        header = tags([tag for line in lines for tag in line.split(',')])
        result['header'] = header
        if not header:
            unknowns.append('header_tag_outside_profile')
        else:
            if header != expected:
                findings.append('header_audience_not_expected')
            elif len(header) > 1:
                notes.append('declared_multilingual_audience')
            if declared and declared[0] not in header:
                findings.append('html_lang_outside_audience')
    return dict(result, verdict='review' if findings else 'unknown' if unknowns else 'consistent')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    path = parser.parse_args().manifest
    print(json.dumps([check(row, path.parent) for row in json.loads(path.read_text(encoding='utf8'))], indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
