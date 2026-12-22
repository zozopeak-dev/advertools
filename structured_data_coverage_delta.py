"""Compare exact-ID Product/Offer evidence across saved JSON-LD snapshots."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from scrapy.http import HtmlResponse


def many(value):
    return value if isinstance(value,list) else [value]


def typed(node, genre):
    return any(s in {genre, 'https://schema.org/'+genre, 'http://schema.org/'+genre}
               for s in many(node.get('@type')) if isinstance(s,str))


def load(when, root):
    if not when or when.get('status') != 200 or not when.get('html_file'):
        return None, None
    path=(root/when['html_file']).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Capture path must stay within manifest directory')
    try:
        html=HtmlResponse(url='https://offline.invalid/',body=path.read_bytes(),encoding='utf-8')
    except FileNotFoundError:
        return None, None
    bad=0
    nodes=[]
    for script in html.xpath('//script[@type]'):
        if script.attrib['type'].strip().lower() != 'application/ld+json':
            continue
        try:
            parsed=json.loads(script.xpath('string(.)').get())
        except (json.JSONDecodeError,RecursionError):
            bad+=1
            continue
        if not isinstance(parsed,(list,dict)):
            bad+=1
            continue
        pending=many(parsed)[:]
        while pending:
            node=pending.pop()
            if isinstance(node,dict):
                nodes.append(node)
                # Index top-level entities, @graph nodes and nested offers only.
                pending.extend(many(node.get('@graph')))
                pending.extend(many(node.get('offers')))
    return nodes,bad


def evidence(nodes, bad, product_id):
    if nodes is None:
        return dict(product='unknown',linked_offer='unknown',malformed_blocks=None)
    waiting='unknown' if bad else 'absent'
    index=defaultdict(list)
    for n in nodes:
        key=n.get('@id')
        if isinstance(key,str):
            index[key].append(n)
    products=[n for n in index[product_id] if typed(n,'Product')]
    has_offer=False
    for product in products:
        for offer in many(product.get('offers')):
            if not isinstance(offer,dict):
                continue
            link=offer.get('@id')
            matches=index[link] if isinstance(link,str) else ()
            if typed(offer,'Offer') or any(typed(n,'Offer') for n in matches):
                has_offer=True
    return dict(product='present' if products else waiting,linked_offer='present' if has_offer else waiting,
                malformed_blocks=bad)


def compare(row, root):
    before=evidence(*load(row.get('before'),root),row['product_id'])
    after=evidence(*load(row.get('after'),root),row['product_id'])
    result={}
    for key in ('product','linked_offer'):
        b,a=before[key],after[key]
        result[key]=('lost' if b=='present' and a=='absent' else
                     'gained' if b=='absent' and a=='present' else
                     'unknown' if 'unknown' in (b,a) else
                     'retained' if a=='present' else 'missing_both')
    return dict(code=row['code'],before=before,after=after,delta=result)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    path=parser.parse_args().manifest
    print(json.dumps([compare(row,path.parent) for row in json.loads(path.read_text(encoding='utf8'))],indent=2))


if __name__=='__main__':
    main()
