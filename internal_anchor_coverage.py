"""Audit internal fragment links using only saved HTML snapshots."""
import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote,urljoin,urlsplit,urlunsplit

BAD_ESCAPE=re.compile(r'%(?![0-9a-fA-F]{2})')


def key(url):
    u=urlsplit(url)
    if u.scheme not in {'https','http'} or not u.hostname or u.username is not None or u.password is not None:
        raise ValueError('Expected absolute HTTP(S) URL without credentials.')
    host=u.hostname.lower();host=f'[{host}]' if ':' in host else host
    port=u.port;default=443 if u.scheme=='https' else 80
    if port is not None and port!=default:host+=f':{port}'
    return urlunsplit((u.scheme,host,u.path or '/',u.query,''))


class Snapshot(HTMLParser):
    def __init__(self):
        super().__init__();self.ids=Counter();self.names=Counter();self.links=[];self.base=None;self.template=0
    def handle_starttag(self,tag,attrs):
        if tag=='template':self.template+=1
        if self.template:return
        a={}
        for name,value in attrs:a.setdefault(name,value)
        if a.get('id'):self.ids[a['id']]+=1
        if tag=='a' and a.get('name'):self.names[a['name']]+=1
        if tag=='base' and self.base is None and 'href' in a:self.base=a['href'] or ''
        if tag in {'a','area'} and a.get('href') and '#' in a['href']:
            self.links.append((self.getpos()[0],a['href']))
    def handle_endtag(self,tag):
        if tag=='template' and self.template:self.template-=1
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)


def finding(source,base,href,docs):
    try:
        url=urljoin(base,href);u=urlsplit(url)
        if u.scheme not in {'http','https'}:return None
        dest=key(url)
    except ValueError:return ('unsupported_url',None,None)
    if urlsplit(source).netloc!=urlsplit(dest).netloc or urlsplit(source).scheme!=urlsplit(dest).scheme:return None
    if not u.fragment:return ('top_navigation',dest,None)
    if ':~:' in u.fragment:return ('unsupported_text_fragment',dest,None)
    if BAD_ESCAPE.search(u.fragment):return ('invalid_fragment_encoding',dest,None)
    try:fragment=unquote(u.fragment,encoding='utf-8',errors='strict')
    except UnicodeError:return ('invalid_fragment_encoding',dest,None)
    if dest not in docs:return ('uncaptured_page',dest,fragment)
    if docs[dest] is None:return ('snapshot_unavailable',dest,fragment)
    doc=docs[dest];n=doc.ids[fragment];legacy=doc.names[fragment]
    if n>1:state='duplicate_id_target'
    elif n==1:state='id_found'
    elif legacy>1:state='duplicate_legacy_target'
    elif legacy==1:state='legacy_anchor_found'
    elif fragment.lower()=='top':state='top_navigation'
    else:state='missing_fragment'
    return (state,dest,fragment)


def inspect(manifest,root):
    docs={};root=root.resolve()
    for row in manifest['snapshots']:
        u=key(row['url']);file=(root/row['html']).resolve()
        if u in docs:raise ValueError('Submit one snapshot per normalized URL.')
        if not file.is_relative_to(root):raise ValueError('Snapshot paths must stay inside the manifest directory.')
        try:
            d=Snapshot();d.feed(file.read_text(encoding='utf-8-sig'));d.close();docs[u]=None if d.template else d
        except (OSError,UnicodeError):docs[u]=None
    links=[];pages=[]
    for url,d in sorted(docs.items()):
        pages.append({'url':url,'snapshot':'available' if d else 'unavailable','duplicate_ids':sorted(s for s,n in d.ids.items() if n>1) if d else []})
        if d is None:continue
        try:base=urljoin(url,d.base) if d.base is not None else url;key(base)
        except ValueError:base=None
        for line,href in d.links:
            f=finding(url,base,href,docs) if base else ('unsupported_base',None,None)
            if f:links.append(dict(source=url,line=line,href=href,state=f[0],destination=f[1],fragment=f[2]))
    counts=dict(sorted(Counter(l['state'] for l in links).items()))
    issue=bool(set(counts)&{'duplicate_id_target','duplicate_legacy_target','missing_fragment'} or any(p['duplicate_ids'] for p in pages))
    unknown=bool(not pages or set(counts)&{'invalid_fragment_encoding','unsupported_url','unsupported_base','unsupported_text_fragment','uncaptured_page','snapshot_unavailable'} or any(p['snapshot']=='unavailable' for p in pages))
    return {'counts':counts,'pages':pages,'links':links,'conclusion':'findings' if issue else 'incomplete' if unknown else 'no_findings_in_captures'}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest',type=Path);p.add_argument('--strict',action='store_true');a=p.parse_args(argv)
    try:
        r=inspect(json.loads(a.manifest.read_text(encoding='utf-8-sig')),a.manifest.resolve().parent)
    except (ValueError,OSError,KeyError,TypeError) as e:p.error(str(e))
    print(json.dumps(r,ensure_ascii=False,indent=2))
    return {'findings':2,'incomplete':3}.get(r['conclusion'],0) if a.strict else 0


if __name__=='__main__':raise SystemExit(main())
