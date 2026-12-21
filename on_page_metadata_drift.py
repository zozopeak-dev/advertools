# SPDX-License-Identifier: MIT
"""Review title, meta description and H1 drift in saved Advertools JSONL crawls."""
import argparse
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
import json
import re
import unicodedata
from urllib.parse import urlsplit

FIELDS = {'title':'Title','meta_desc':'Meta description','h1':'H1'}


def load(path):
    rows = {}
    with path.open(encoding='utf-8-sig') as source:
        for n,line in enumerate(source,1):
            if not line.strip(): continue
            try:
                row=json.loads(line)
                if not isinstance(row,dict): raise ValueError('expected an object')
                u=row.get('url')
                if not isinstance(u,str) or any(c.isspace() or ord(c)<32 or c=='\\' for c in u):
                    raise ValueError('expected an absolute HTTP(S) URL with no whitespace')
                parsed=urlsplit(u)
                if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username is not None or '#' in u:
                    raise ValueError('expected an HTTP(S) URL without credentials or a fragment')
                _ = parsed.port
                status=row.get('status')
                if type(status) is not int or not 100 <= status <= 599: raise ValueError('expected numeric HTTP status')
                if u in rows: raise ValueError('URL occurs more than once; deduplicate before comparing')
                rows[u]=(status,{name:normalize(row.get(name)) for name in FIELDS})
            except ValueError as e:
                raise ValueError(f'{path.name}, line {n}: {e}') from e
    if not rows: raise ValueError(f'{path.name}: no crawl rows found')
    return rows


def normalize(value):
    if value is None: return ()
    if not isinstance(value,str): raise ValueError('title, meta_desc and h1 must be Advertools strings or null')
    values=[' '.join(unicodedata.normalize('NFC',part).split()) for part in value.split('@@')]
    return tuple(values) if any(values) else ()


def template(url, rules):
    path=urlsplit(url).path or '/'
    for prefix,name in sorted(rules.items(),key=lambda p:(-len(p[0]),p[0])):
        if prefix=='/' or path==prefix or path.startswith(prefix+'/'): return name
    return 'other'


def duplicates(rows, exclude):
    groups=defaultdict(list)
    for url,(status,meta) in sorted(rows.items()):
        if status!=200 or url in exclude: continue
        for field,values in meta.items():
            if len(values)==1: groups[(field,values[0].casefold())].append(url)
    return {key:members for key,members in groups.items() if len(members)>1}


def compare(before, after, rules=None, exclude=None):
    rules,exclude=rules or {},exclude or {}
    urls=before.keys()|after.keys()
    unknown=set(exclude)-urls
    if unknown: raise ValueError(f'{len(unknown)} configured exclusion URL(s) were not found in either crawl')
    events=[];counts=Counter();templates=defaultdict(Counter)
    def emit(kind,url,field='',old=None,new=None,note=''):
        events.append(dict(kind=kind,url=url,template=template(url,rules),field=field,before=old,after=new,note=note))
        counts[kind]+=1;templates[events[-1]['template']][kind]+=1
    for u in sorted(urls):
        if u in exclude:
            emit('excluded',u,note=exclude[u]);continue
        if u not in before: emit('current only',u,new=after[u][0])
        elif u not in after: emit('baseline only',u,old=before[u][0]);continue
        if after[u][0]!=200 or (u in before and before[u][0]!=200):
            emit('non-200',u,old=before[u][0] if u in before else None,new=after[u][0],note='Matched drift requires HTTP 200 in both crawls')
        if after[u][0]!=200: continue
        current=after[u][1]
        comparable=u in before and before[u][0]==200
        if comparable:
            counts['compared']+=1;templates[template(u,rules)]['compared']+=1
        was=before[u][1] if comparable else None
        for f,now in current.items():
            old=was[f] if was is not None else None
            if not now:
                emit('missing',u,f,old,now,'newly missing' if old else 'missing in current crawl')
            elif len(now)>1:
                emit('multiple',u,f,old,now,'Advertools joined multiple tag values, including blank positions if present')
            elif old is not None and old!=now:
                emit('changed',u,f,old,now,'filled' if not old else '')
    old_group,new_group=duplicates(before,exclude),duplicates(after,exclude)
    groups=[]
    for field,key in sorted(old_group.keys()|new_group.keys()):
        a,b=old_group.get((field,key),[]),new_group.get((field,key),[])
        status='new' if not a else 'cleared' if not b else 'unchanged' if a==b else 'membership changed'
        groups.append(dict(field=field,match=key,before=a,after=b,status=status))
        counts['duplicate groups '+status]+=1
    warnings=[f'No non-empty {FIELDS[field]} was captured in the {name} snapshot. Confirm that field was collected; missing text could be an input coverage issue.'
              for name,rows in [('baseline',before),('current',after)] for field in FIELDS
              if not any(status==200 and u not in exclude and meta.get(field) for u,(status,meta) in rows.items())]
    return dict(summary=dict(sorted(counts.items())),templates={name:dict(sorted(value.items())) for name,value in sorted(templates.items())},events=events,duplicate_groups=groups,warnings=warnings)


def html_report(data):
    html=lambda value: escape(str(value))
    display=lambda val: ' · '.join(part if part else '[blank]' for part in val) if isinstance(val,(list,tuple)) else '' if val is None else str(val)
    row=lambda *values: '<tr>'+''.join('<td>'+html(display(v))+'</td>' for v in values)+'</tr>'
    table=lambda headers,rows: '<section><table><thead><tr>'+''.join('<th>'+html(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+rows+'</tbody></table></section>'
    label=lambda key: FIELDS.get(key,key)
    counts=data['summary'];events=data['events'];groups=data['duplicate_groups']
    warnings=''.join(f'<p>{html(warning)}</p>' for warning in data['warnings'])
    current_dups=sum(bool(g['after']) for g in groups)
    cards=''.join(f'<article><b>{value}</b><span>{html(name)}</span></article>' for name,value in [('Matched pages',counts.get('compared',0)),('Changed fields',counts.get('changed',0)),('Missing fields',counts.get('missing',0)),('Current duplicate groups',current_dups),('Excluded URLs',counts.get('excluded',0))])
    tmpl=''.join(row(name, c.get('compared',0),c.get('changed',0),c.get('missing',0),c.get('multiple',0),c.get('excluded',0)) for name,c in data['templates'].items())
    issue=''.join(row(e['kind'],e['template'],e['url'],label(e['field']),e['before'],e['after'],e['note']) for e in events)
    dup=''.join(row(g['status'],label(g['field']),g['match'],g['before'],g['after']) for g in groups)
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>On-Page Metadata Drift</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#101c2f;color:#eef5ff;font:15px/1.45 system-ui}}main{{max-width:1250px;margin:auto;padding:24px 20px}}h1{{font-size:clamp(28px,5vw,48px);margin:.22rem 0}}h2{{margin:1.35rem 0 .28rem}}p{{color:#c8d7e9}}small,article b{{color:#9ee4ce}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px}}article,section{{border:1px solid #385570;background:#192d46;border-radius:10px;padding:10px}}article b,article span{{display:block}}article b{{font-size:26px}}section{{overflow-x:auto}}table{{border-collapse:collapse;width:100%}}th,td{{padding:8px 7px;text-align:left;vertical-align:top;border-bottom:1px solid #385570;overflow-wrap:anywhere}}th{{color:#b7e9f4;white-space:nowrap}}td:nth-child(2){{min-width:88px}}td:nth-child(3){{min-width:110px}}</style></head><body><main><small>ADVERTOOLS / SAVED CRAWL COMPARISON</small><h1>On-Page Metadata Drift</h1><p>Offline review of titles, descriptions and H1s. URL coverage labels describe the crawl files, not site deletions.</p>{warnings}<div class="cards">{cards}</div><h2>Review by template</h2>{table(('Template','Compared','Changed','Missing','Multiple','Excluded'),tmpl)}<h2>Changes and coverage</h2>{table(('Finding','Template','URL','Field','Baseline','Current','Note'),issue or row('No changes or coverage findings'))}<h2>Duplicate groups</h2>{table(('Status','Field','Text (folded)','Baseline URLs','Current URLs'),dup or row('No duplicate groups'))}</main></body></html>'''


def configuration(path):
    if path is None: return {},{}
    obj=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(obj,dict) or obj.keys()-{'templates','exclude'}: raise ValueError('Only templates and exclude are supported in config')
    rules,exclude=obj.get('templates',{}),obj.get('exclude',{})
    if not all(isinstance(v,dict) and all(isinstance(s,str) and s.strip() for s in v.values()) for v in (rules,exclude)):
        raise ValueError('Config templates and exclusions must map to non-empty labels and reasons')
    if any(not re.fullmatch(r'/[^?#\s]*',key) or key!='/' and key.endswith('/') for key in rules):
        raise ValueError('Template keys are slash-prefixed path segments; no final slash except /')
    return rules,exclude


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('baseline',type=Path);p.add_argument('current',type=Path)
    p.add_argument('--config',type=Path);p.add_argument('--json',type=Path,required=True);p.add_argument('--html',type=Path,required=True)
    a=p.parse_args()
    try:
        if a.json.resolve()==a.html.resolve() or a.json.exists() or a.html.exists():
            raise ValueError('Choose two distinct, new output paths')
        data=compare(load(a.baseline),load(a.current),*configuration(a.config))
        with a.json.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,ensure_ascii=False)
        with a.html.open('x',encoding='utf-8') as f:f.write(html_report(data))
    except (OSError,ValueError) as e:p.error(str(e))
    for key,value in data['summary'].items():print(f'{key}: {value}')


if __name__=='__main__':main()
