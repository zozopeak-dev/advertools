# SPDX-License-Identifier: MIT
"""Compare selected JSON-LD type and property coverage in two saved crawl exports."""
from __future__ import annotations
import argparse
from collections import defaultdict
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit,urlunsplit

FIELD='schema_nodes'
NAME=re.compile('[A-Za-z_][A-Za-z0-9_-]{0,63}')


def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError('Duplicate JSON object key.')
        d[k]=v
    return d


def invalid_num(_):raise ValueError('Non-standard JSON numeric value.')


def parse(s):return json.loads(s,object_pairs_hook=unique,parse_constant=invalid_num)


def url(raw):
    if not isinstance(raw,str) or not (1<=len(raw)<=2200) or re.search(r'[\s\\\x00-\x1f\x7f]',raw):return None
    try:
        p=urlsplit(raw)
        if p.scheme not in ('http','https') or not p.hostname or p.username is not None or p.password is not None or p.fragment:return None
        host=p.hostname.lower();host=f'[{host}]' if ':' in host else host.encode('idna').decode('ascii')
        net=host if p.port in (None,443 if p.scheme=='https' else 80) else f'{host}:{p.port}'
        return urlunsplit((p.scheme,net,p.path or '/',p.query,''))
    except (UnicodeError,ValueError):return None


def schema_type(raw):
    if not isinstance(raw,str):return None
    v=re.sub(r'^https?://schema[.]org/','',raw.strip())
    return v if NAME.fullmatch(v) else None


def rulefile(path):
    with path.open('rb') as f: raw=f.read(80_001)
    if len(raw)>80_000:raise ValueError('Rules file too large.')
    d=parse(raw.decode('utf-8-sig'))
    if not isinstance(d,dict) or not 1<=len(d)<=30:raise ValueError('Rules must map 1 to 30 Schema.org type names to field arrays.')
    result={}
    for name,fields in d.items():
        key=schema_type(name)
        if not key or key in result or not isinstance(fields,list) or len(fields)>12:raise ValueError('Each rule must have a distinct type and at most 12 fields.')
        if any(not isinstance(f,str) or not 1<=len(f.split('.'))<=5 or not all(NAME.fullmatch(p) for p in f.split('.')) for f in fields) or len(set(fields))!=len(fields):raise ValueError('Choose distinct field paths such as offers.price.')
        result[key]=fields
    return result


class Snippets(HTMLParser):
    def __init__(self,markup):
        super().__init__(convert_charrefs=False);self.nodes=[];self.current=None;self.bad=False;self.feed(markup);self.close()
        if self.current is not None:self.bad=True
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag!='script' or self.current is not None or len(a)!=len(attrs) or (a.get('type') or '').strip().casefold()!='application/ld+json' or 'src' in a:self.bad=True
        else:self.current=[]
    def handle_endtag(self,tag):
        if tag!='script' or self.current is None:self.bad=True
        else:self.nodes.append(''.join(self.current));self.current=None
    def handle_data(self,text):
        if self.current is not None:self.current.append(text)
        elif re.fullmatch(r'(?:\s|@@)*',text) is None:self.bad=True
    def handle_comment(self,data):self.bad=True


def scripts(raw):
    if isinstance(raw,list):
        if any(not isinstance(x,str) for x in raw):raise ValueError('Script arrays must contain JSON text strings.')
        return raw
    if not isinstance(raw,str):raise ValueError('Invalid script capture field.')
    scan=Snippets(raw)
    if scan.bad or (raw.strip() and not scan.nodes):raise ValueError('Cannot recover complete JSON-LD script elements.')
    return scan.nodes


def objects(data):
    todo=[data];limit=0
    while todo:
        x=todo.pop();limit+=1
        if limit>1000:raise ValueError('Too many top-level/@graph nodes.')
        if isinstance(x,list):todo.extend(reversed(x))
        elif isinstance(x,dict):
            t=x.get('@type',[])
            if isinstance(t,str):t=[t]
            if not isinstance(t,list) or any(not isinstance(v,str) for v in t):raise ValueError('Type is not a string or string array.')
            for typ in sorted({v for s in t if (v:=schema_type(s))}):yield typ,x
            if '@graph' in x:todo.append(x['@graph'])
        else:raise ValueError('Script must contain JSON-LD objects or arrays.')


def found(o,steps):
    if isinstance(o,list):return any(found(x,steps) for x in o)
    if steps:return isinstance(o,dict) and steps[0] in o and found(o[steps[0]],steps[1:])
    if isinstance(o,str):return bool(o.strip())
    if isinstance(o,dict):return bool(o)
    return o is not None


def page(raw,rules):
    try: state=scripts(raw)
    except ValueError:return {},1
    if len(state)>30:return {},1
    good=defaultdict(list);errors=0
    for s in state:
        try:
            if not 1<=len(s)<=200_000:raise ValueError('Empty or oversized script.')
            parsed=list(objects(parse(s)))
        except (ValueError,RecursionError):errors+=1;continue
        for kind,obj in parsed:
            if kind in rules:good[kind].append({f for f in rules[kind] if found(obj,f.split('.'))})
    return {k:{'fields':set.union(*all_sets),'complete':any(len(v)==len(rules[k]) for v in all_sets)} for k,all_sets in good.items()},errors


def load(path,rules):
    rows={};saw_scripts=False
    with path.open('rb') as f:
        n=0
        while line:=f.readline(1_500_001):
            n+=1
            if not line.strip():continue
            try:
                if len(line)>1_500_000:raise ValueError('Row exceeded 1.5 MB.')
                d=parse(line.decode('utf-8-sig'))
                if not isinstance(d,dict) or type(d.get('status')) is not int or not 100<=d['status']<=599:raise ValueError('Expected an object with HTTP status.')
                u=url(d.get('url'))
                if not u or u in rows or len(rows)>=10_000:raise ValueError('Missing, repeated, invalid URL or crawl over 10,000 rows.')
                if FIELD not in d and any(k.startswith('jsonld_') for k in d):raise ValueError('JSON-LD indicators found without schema_nodes. Re-export complete script elements.')
                captured=FIELD in d
                saw_scripts|=captured
                t=d.get('template') or ('/'+urlsplit(u).path.strip('/').split('/')[0]);
                if not isinstance(t,str) or len(t)>120:raise ValueError('Template must be a short string.')
                present,errors=page(d.get(FIELD,[]),rules)
                rows[u]={'template':t,'present':present,'errors':errors,'status':d['status'],'captured':captured}
            except (ValueError,TypeError,RecursionError) as e:raise ValueError(f'{path.name}, row {n}: {e}') from e
    if not rows:raise ValueError(f'{path.name}: no usable rows.')
    if not saw_scripts:raise ValueError(f'{path.name}: no schema_nodes field. For a verified absence, include schema_nodes as an empty array in at least one row.')
    return rows


def compare(baseline,current,rules,strict=False):
    matched=baseline.keys() & current.keys();matrix={};findings=[];comp=0
    def emit(u,template,code,detail,kind=''):
        findings.append({'url':u,'template':template,'code':code,'type':kind,'detail':detail})
    for u in sorted(matched):
        a,b=baseline[u],current[u];t=a['template']
        if t!=b['template']:emit(u,t,'template_changed',f'Current template label is {b["template"]}. Grouped under baseline template.')
        if a['errors'] or b['errors']:emit(u,t,'parse_unknown',f'{a["errors"]} baseline and {b["errors"]} current script errors. Coverage change unknown.');continue
        if a['status']!=200 or b['status']!=200:emit(u,t,'http_excluded',f'Baseline HTTP {a["status"]}; current HTTP {b["status"]}. Not compared.');continue
        if not a.get('captured',True) or not b.get('captured',True):
            sides=' and '.join(side for side,r in (('baseline',a),('current',b)) if not r.get('captured',True))
            emit(u,t,'capture_missing',f'JSON-LD capture field missing in {sides}. Coverage change unknown.');continue
        comp+=1
        for kind,fields in rules.items():
            aa=a['present'].get(kind);bb=b['present'].get(kind)
            row=matrix.setdefault((t,kind),{'template':t,'type':kind,'compared':0,'baseline_type':0,'current_type':0,'baseline_complete':0,'current_complete':0});row['compared']+=1
            row['baseline_type']+=aa is not None;row['current_type']+=bb is not None
            row['baseline_complete']+=bool(aa and aa['complete']);row['current_complete']+=bool(bb and bb['complete'])
            if aa and not bb:emit(u,t,'type_lost','Type present in baseline is not in current capture.',kind)
            elif aa and bb:
                lost=sorted(aa['fields']-bb['fields'])
                if lost:emit(u,t,'field_lost','Previously covered fields missing: '+', '.join(lost)+'.',kind)
                elif aa['complete'] and not bb['complete']:emit(u,t,'cohesion_lost','No single current object contains all monitored fields.',kind)
            elif bb:emit(u,t,'type_added','New monitored type in the current capture.',kind)
    losses=sum(x['code'] in ('type_lost','field_lost','cohesion_lost') for x in findings)
    unknowns=sum(x['code'] in ('parse_unknown','http_excluded','capture_missing') for x in findings)
    rank={'type_lost':0,'field_lost':0,'cohesion_lost':0,'parse_unknown':1,'http_excluded':2,'capture_missing':3,'template_changed':4,'type_added':5}
    return {'matched':len(matched),'compared':comp,'losses':losses,'excluded_pairs':unknowns,'baseline_only':sorted(baseline.keys()-matched),'current_only':sorted(current.keys()-matched),'baseline_script_errors':sum(x['errors'] for x in baseline.values()),'current_script_errors':sum(x['errors'] for x in current.values()),'matrix':[matrix[k] for k in sorted(matrix)],'findings':sorted(findings,key=lambda k:(rank[k['code']],k['url'],k['type'])),'passed':not (losses or (strict and (unknowns or not comp)))}


def render(r,limit):
    esc=lambda v:escape(str(v),quote=True)
    def tr(values):return '<tr>'+''.join(f'<td>{esc(v)}</td>' for v in values)+'</tr>'
    matrix=''.join(tr((x['template'],x['type'],x['compared'],f'{x["baseline_type"]} → {x["current_type"]}',f'{x["baseline_complete"]} → {x["current_complete"]}')) for x in r['matrix'][:limit]) or '<tr><td colspan="5">No clean matched URLs to compare.</td></tr>'
    labels={'type_lost':'Type lost','field_lost':'Field lost','cohesion_lost':'Fields split across objects','parse_unknown':'Script parse error','http_excluded':'HTTP status excluded','capture_missing':'Capture missing','template_changed':'Template changed','type_added':'Type added'}
    issues=''.join(tr((labels[x['code']],x['url'],x['type'],x['detail'])) for x in r['findings'][:limit]) or '<tr><td colspan="4">No changes found for the selected rules.</td></tr>'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SEO Structured Data Coverage</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#101c31;color:#f1f7ff;font:16px/1.5 system-ui}}main{{max-width:1120px;margin:auto;padding:1.5rem 1rem}}h1{{font-size:clamp(2rem,5vw,3rem);margin:.25rem 0}}p,small{{color:#c6d7ed}}.tag,strong{{color:#a5ebdf}}.stats{{display:flex;flex-wrap:wrap;gap:.6rem;margin:.8rem 0}}.stats b,.wrap{{background:#1b304a;border:1px solid #405d7c;border-radius:.65rem;padding:.45rem .7rem}}.wrap{{overflow:auto;padding:0}}table{{min-width:750px;width:100%;border-collapse:collapse;text-align:left}}td,th{{padding:.55rem .65rem;border-bottom:1px solid #415c78;overflow-wrap:anywhere}}th{{background:#263e5a;white-space:nowrap}}.findings th:nth-child(1){{width:17%}}.findings th:nth-child(2){{width:32%}}.findings th:nth-child(3){{width:12%}}h2{{margin:.8rem 0 .35rem}}
</style></head><body><main><div class="tag">Advertools extension · Offline JSON-LD checks</div><h1>SEO Structured Data Coverage</h1><div class="stats"><b>{'BLOCKED' if not r['passed'] else 'PASS' if r['compared'] and not r['excluded_pairs'] else 'REVIEW'}</b><b>{r['compared']}/{r['matched']} URL pairs compared</b><b>{r['losses']} confirmed coverage losses</b><b>Script errors {r['baseline_script_errors']} → {r['current_script_errors']}</b></div><p>{len(r['baseline_only'])} baseline-only and {len(r['current_only'])} current-only URLs excluded. Missing captures, parse errors and non-200 pairs are not counted as losses.</p><h2>Matched coverage by template</h2><small>Baseline → current. Complete means one object contains all selected fields.</small><div class="wrap" role="region" aria-label="Coverage matrix" tabindex="0"><table><thead><tr><th>Template</th><th>Type</th><th>Compared URLs</th><th>Type on page</th><th>Complete on page</th></tr></thead><tbody>{matrix}</tbody></table></div><h2>Review findings</h2><small>Showing {min(len(r['findings']),limit)} of {len(r['findings'])}; full results in JSON.</small><div class="wrap" role="region" aria-label="Review findings" tabindex="0"><table class="findings"><thead><tr><th>Finding</th><th>URL</th><th>Type</th><th>Detail</th></tr></thead><tbody>{issues}</tbody></table></div><p>Checks only the types and fields you selected. It does not validate the full schema, content quality or Google's rich-result eligibility.</p></main></body></html>'''


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('baseline',type=Path);p.add_argument('current',type=Path);p.add_argument('rules',type=Path);p.add_argument('--html',type=Path);p.add_argument('--json',type=Path);p.add_argument('--strict',action='store_true');p.add_argument('--limit',type=int,default=50);a=p.parse_args(argv)
    if not 1<=a.limit<=200:p.error('Report limit must be between 1 and 200.')
    try:
        paths=[x.resolve() for x in (a.baseline,a.current,a.rules,a.html,a.json) if x]
        if len(set(paths))!=len(paths):raise ValueError('Use distinct input and report paths.')
        rules=rulefile(a.rules);r=compare(load(a.baseline,rules),load(a.current,rules),rules,a.strict)
        if a.html:a.html.write_text(render(r,a.limit),encoding='utf-8')
        if a.json:a.json.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f"{'PASS' if r['passed'] else 'BLOCKED'} | {r['compared']}/{r['matched']} comparable URLs | {r['losses']} coverage losses | {r['excluded_pairs']} {'pair needs' if r['excluded_pairs']==1 else 'pairs need'} review")
        return 0 if r['passed'] else 1
    except (OSError,ValueError,RecursionError) as e:p.exit(2,f'Input or report error: {e}\n')

if __name__=='__main__':raise SystemExit(main())
