"""Check HTML-head hreflang links against saved UTF-8 snapshots only."""
import argparse
from collections import Counter,defaultdict
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit,urlunsplit

LABEL=re.compile(r'(?:[a-z]{2}(?:-[a-z]{4})?(?:-[a-z]{2})?|x-default)\Z',re.ASCII)


def identify(value):
    if not value or any(ord(c)<=32 for c in value):raise ValueError('Expected a fully qualified alternate URL.')
    u=urlsplit(value)
    if u.scheme not in {'https','http'} or not u.hostname or u.username is not None or u.password is not None or '#' in value:
        raise ValueError('Expected an absolute HTTP(S) URL without credentials or fragments.')
    host=u.hostname.lower();host=f'[{host}]' if ':' in host else host
    if u.port and u.port!=(443 if u.scheme=='https' else 80):host+=f':{u.port}'
    return urlunsplit((u.scheme,host,u.path or '/',u.query,''))


class Head(HTMLParser):
    def __init__(self):super().__init__();self.active=False;self.complete=False;self.depth=0;self.links=defaultdict(set);self.invalid=[]
    def handle_starttag(self,tag,attrs):
        if tag=='template' and self.active:self.depth+=1
        if self.depth:return
        if tag=='head' and not self.complete:self.active=True
        if tag=='body' and self.active:self.handle_endtag('head')
        if tag!='link' or not self.active:return
        a={}
        for k,v in attrs:a.setdefault(k,v)
        if 'hreflang' not in a or 'alternate' not in (a.get('rel') or '').lower().split():return
        label=(a['hreflang'] or '').lower().strip()
        try:
            if not LABEL.fullmatch(label) or any(k in a for k in ('media','type','title')):raise ValueError('Unsupported label or combined alternate representation.')
            dest=identify(a.get('href'));self.links[label].add(dest)
        except ValueError as e:self.invalid.append({'line':self.getpos()[0],'label':label,'state':'unsupported_annotation','detail':str(e)})
    def handle_endtag(self,tag):
        if self.depth:
            if tag=='template':self.depth-=1
        elif tag=='head' and self.active:self.active=False;self.complete=True
    def handle_startendtag(self,tag,attrs):self.handle_starttag(tag,attrs)


def index(manifest,root):
    data={};root=root.resolve()
    for row in manifest['snapshots']:
        url=identify(row['url']);path=(root/row['html']).resolve()
        if not path.is_relative_to(root):raise ValueError('Snapshot paths must stay inside the manifest directory.')
        if url in data:raise ValueError('Use one snapshot per normalized URL.')
        data[url]=None
        try:
            h=Head();h.feed(path.read_text(encoding='utf-8-sig'));h.close()
            if h.complete:data[url]=h
        except (ValueError,OSError,UnicodeError):pass
    return data


def state(src,dst,label,head,data,self_labels):
    if len(head.links[label])>1:return 'conflicting_locale_targets'
    if src==dst:return 'self_link'
    if dst not in data:return 'uncaptured_alternate'
    target=data[dst]
    if target is None:return 'alternate_head_unavailable'
    if not self_labels:return 'source_locale_unconfirmed'
    routes=[target.links.get(code,set()) for code in self_labels]
    if any(x=={src} for x in routes):return 'reciprocal'
    if any(src in x for x in routes):return 'ambiguous_return'
    if any(x for x in routes):return 'mismatched_return'
    return 'return_link_unconfirmed' if target.invalid else 'missing_return'


def inspect(manifest,root):
    data=index(manifest,root);pages=[];counts=Counter()
    for url,head in sorted(data.items()):
        if head is None:
            pages.append({'url':url,'head':'unavailable','self_labels':[],'annotations':[]});counts['snapshot_head_unavailable']+=1;continue
        self_labels=sorted(code for code,urls in head.links.items() if urls=={url})
        annotations=head.invalid.copy()
        if not head.links and not head.invalid:annotations.append({'state':'no_hreflang_observed'})
        if head.links and not self_labels:
            annotations.append({'state':'self_link_unconfirmed' if head.invalid else 'missing_self_link'})
        for label,locs in sorted(head.links.items()):
            for alt in sorted(locs):annotations.append({'label':label,'alternate':alt,'state':state(url,alt,label,head,data,self_labels)})
        counts.update(a['state'] for a in annotations);pages.append({'url':url,'head':'complete','self_labels':self_labels,'annotations':annotations})
    bad={'missing_self_link','conflicting_locale_targets','missing_return','mismatched_return','ambiguous_return'}
    unknown=set(counts)-bad-{'self_link','reciprocal'}
    result='findings' if set(counts)&bad else 'incomplete' if unknown or not data else 'no_findings_in_captures'
    return {'result':result,'counts':dict(sorted(counts.items())),'pages':pages}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest',type=Path);p.add_argument('--strict',action='store_true');a=p.parse_args(argv)
    try:r=inspect(json.loads(a.manifest.read_text(encoding='utf-8-sig')),a.manifest.resolve().parent)
    except (TypeError,ValueError,OSError,KeyError) as e:p.error(str(e))
    print(json.dumps(r,ensure_ascii=False,indent=2));return {'findings':2,'incomplete':3}.get(r['result'],0) if a.strict else 0


if __name__=='__main__':raise SystemExit(main())
