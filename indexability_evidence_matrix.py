"""Review noindex evidence in complete saved captures, not actual indexing."""
import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re

MEDIA=re.compile(r'[a-z0-9.+-]+/[a-z0-9.+-]+\Z',re.ASCII)
AGENT=re.compile(r'[a-z][a-z0-9_-]*\Z',re.ASCII)
PARAMS={'max-snippet','max-image-preview','max-video-preview','unavailable_after'}


def directive_set(value):
    rules=set()
    for token in value.lower().split(','):
        token=token.strip()
        if ':' in token:
            key=token.split(':',1)[0].strip()
            if key=='unavailable_after':
                rules.add('unavailable_after')
            elif key not in PARAMS:
                rules.add('ambiguous_syntax')
        elif token in {'noindex','none','all','index'}:
            rules.add(token)
        elif token and token.split()[0] in {'noindex','none','all','index'}:
            rules.add('ambiguous_syntax')
    return rules


class SavedHead(HTMLParser):
    def __init__(self,agent):
        super().__init__();self.agent=agent;self.tags={};self.depth=0;self.head=False;self.complete=False
    def handle_starttag(self,tag,attrs):
        if tag=='template' and self.head:
            self.depth+=1
        if self.depth:return
        if tag=='head' and not self.complete:self.head=True
        elif tag=='body' and self.head:self.handle_endtag('head')
        if self.head and tag=='meta':
            # The HTML tokenizer keeps the first occurrence of each attribute.
            values={}
            for key,value in attrs:values.setdefault(key,value)
            name=(values.get('name') or '').strip().lower()
            if name in {'robots',self.agent}:
                self.tags.setdefault(name,set()).update(directive_set(values.get('content') or ''))
    def handle_endtag(self,tag):
        if self.depth:
            if tag=='template':self.depth-=1
            return
        if tag=='head' and self.head:self.head=False;self.complete=True
    def handle_startendtag(self,tag,attrs):
        if tag=='template': self.handle_starttag(tag,attrs)
        else:super().handle_startendtag(tag,attrs)


def headers(lines,agent):
    out={}
    for field in lines:
        value=field.strip().lower();prefix,sep,rest=value.partition(':')
        scope='global'
        if sep and ',' not in prefix and prefix.strip() not in PARAMS and AGENT.fullmatch(prefix.strip()):
            scope=prefix.strip();value=rest
        if scope in {'global',agent}:out.setdefault(scope,set()).update(directive_set(value))
    return out


def review_one(row,root,agent):
    url=row['url'];status=row.get('status');body='not_required';head={};via={};limits=[]
    if type(status) is not int or not 100<=status<=599:
        result='response_unavailable'
    elif 300<=status<400:
        result='redirect_response' if status!=304 else 'cached_body_required'
    elif status>=400:
        result='http_failure'
    elif status in {204,205}:
        result='no_content_response'
    elif status!=200:
        result='unsupported_or_partial_response'
    else:
        media=row.get('media_type')
        if isinstance(media,str):media=media.split(';',1)[0].strip().lower()
        tags=row.get('x_robots_tag',[])
        if not isinstance(tags,list) or any(not isinstance(tag,str) for tag in tags):raise ValueError('x_robots_tag must be an array of saved field values')
        via=headers(tags,agent)
        if row.get('headers_complete') is not True:limits.append('headers_incomplete')
        if not isinstance(media,str) or not MEDIA.fullmatch(media):limits.append('media_type_missing_or_invalid')
        elif media=='application/xhtml+xml':limits.append('xhtml_not_evaluated')
        if media=='text/html':
            file=row.get('html');body='head_unavailable'
            if isinstance(file,str) and file:
                path=(root/file).resolve()
                if path.is_relative_to(root.resolve()) and path.is_file():
                    try:
                        dom=SavedHead(agent);dom.feed(path.read_text(encoding='utf-8-sig'));dom.close();head=dom.tags
                        body='head_complete' if dom.complete else 'head_incomplete'
                    except (OSError,ValueError): pass
            if body!='head_complete':limits.append(body);head={}
        all_rules=set().union(*head.values(),*via.values())
        if 'ambiguous_syntax' in all_rules:limits.append('ambiguous_directive_syntax')
        if 'unavailable_after' in all_rules:limits.append('time_rule_not_evaluated')
        if all_rules & {'noindex','none'}:result='noindex_declared'
        elif limits:result='evidence_incomplete'
        else:result='no_noindex_observed'
    return {'url':url,'status':status,'state':result,'body':body,'limits':limits,
            'meta':{k:sorted(v) for k,v in sorted(head.items())},'headers':{k:sorted(v) for k,v in sorted(via.items())}}


def inspect(manifest,root,agent):
    if not isinstance(agent,str) or not AGENT.fullmatch(agent) or agent in {'global','robots'}:raise ValueError('invalid exact crawler identifier')
    rows=manifest['captures']
    if len({x['url'] for x in rows})!=len(rows):raise ValueError('use one capture per URL')
    result=[review_one(row,root,agent) for row in sorted(rows,key=lambda r:r['url'])]
    return {'agent':agent,'pages':result,'counts':dict(sorted(Counter(row['state'] for row in result).items()))}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest',type=Path);p.add_argument('--agent',default='googlebot');p.add_argument('--strict',action='store_true');a=p.parse_args(argv)
    try:r=inspect(json.loads(a.manifest.read_text(encoding='utf-8-sig')),a.manifest.resolve().parent,a.agent.lower())
    except (OSError,ValueError,TypeError,KeyError) as e:p.error(str(e))
    print(json.dumps(r,ensure_ascii=False,indent=2))
    return 2 if a.strict and r['counts'].get('noindex_declared') else 0


if __name__=='__main__':raise SystemExit(main())
