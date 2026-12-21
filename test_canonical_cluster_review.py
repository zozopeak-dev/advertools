# SPDX-License-Identifier: MIT
from html import escape
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from canonical_cluster_review import declaration,load,policy,review,review_html

ROOT='https://fixture.invalid'
URL=lambda path:ROOT+'/'+path


def fixture(path,fixed=False):
    from advertools.spider import SEOSitemapSpider
    from scrapy import Request
    from scrapy.http import HtmlResponse
    spider=SEOSitemapSpider(ROOT,'False','fixture.invalid','None','None','None','None','{}','{}','{}','None','None')
    pages={'product':(200,['product']),'color':(200,['product']),'edition':(200,['product' if fixed else 'color']),
        'loop-a':(200,['product' if fixed else 'loop-b']),'loop-b':(200,['loop-b' if fixed else 'loop-a']),
        'down':(200,['down']) if fixed else (503,[]),'archived':(200,['down']),
        'mixed':(200,['mixed'] if fixed else ['product','color']), 'unknown':(200,['not-in-capture'])}
    records=[]
    for name,(status,declared) in pages.items():
        u=URL(name); req=Request(u)
        inner=''.join(f'<link rel="canonical" href="{escape(URL(v),quote=True)}">' for v in declared)
        result=next(spider.parse(HtmlResponse(u,request=req,status=status,body=f'<html><head><title>Fixture</title>{inner}</head></html>'.encode(),encoding='utf-8')))
        records.append({k:result[k] for k in ('url','status','canonical') if k in result})
    path.write_text(''.join(json.dumps(r)+'\n' for r in records),encoding='utf-8')
    return {URL('color'):URL('product'),URL('edition'):URL('product'),URL('unknown'):URL('not-in-capture')}


class Canonical(unittest.TestCase):
    def test_actual_crawler_identifies_cases_and_intent(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'fixture.jsonl';plan=fixture(p);data=review(load(p),plan)
        self.assertEqual(data['summary'],{'chain':1,'consolidated':1,'loop':2,'multiple declarations':1,'plan matches':1,'plan matches via chain':1,'plan unverified':1,'self':1,'target not captured':1,'target unavailable':1,'unavailable':1})
        self.assertEqual(data['clusters'],{URL('product'):[URL('color'),URL('edition')]})
    def test_corrected_keeps_uncaptured_target_unknown(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'fixture.jsonl';plan=fixture(p,True);data=review(load(p),plan)
        self.assertEqual(data['summary'],{'consolidated':4,'plan matches':2,'plan unverified':1,'self':4,'target not captured':1})
    def test_relative_needs_explicit_base_and_invalid_is_distinct(self):
        s=URL('a');base=URL('sub/index')
        self.assertEqual(declaration(s,200,'../a',base)[0],'self')
        self.assertEqual(declaration(s,200,'../a',None)[0],'relative without base')
        self.assertEqual(declaration(s,200,'jav\tascript:x',base)[0],'invalid declaration')
        self.assertEqual(declaration(s,200,'https://a.invalid/x#token',base)[0],'invalid declaration')
        self.assertEqual(declaration(s,200,'@@ '+URL('a'),None)[0],'multiple declarations')
    def test_cycle_leading_edge_and_deep_chain(self):
        n=2200;row={URL(str(i)):(200,URL(str(i+1)),None) for i in range(n)};row[URL(str(n))]=(200,URL(str(n)),None)
        result=review(row);i={r['url']:r for r in result['rows']}
        self.assertEqual((i[URL('0')]['hops'],i[URL('0')]['status']),(n,'chain'))
        row[URL(str(n))]=(200,URL(str(n-2)),None);result=review(row);i={r['url']:r for r in result['rows']}
        self.assertEqual((i[URL('0')]['hops'],i[URL('0')]['status']),(n+1,'loop'))
    def test_plan_mismatch_source_missing_and_html_escaping(self):
        a,b=URL('a'),URL('b');data=review({a:(200,a,None)},{a:b,b:a})
        self.assertEqual([x['plan'] for x in data['rows']],['different target','unverified'])
        line=URL('?q=<tag>');self.assertIn('&lt;tag&gt;',review_html(review({line:(200,line,None)})))
    def test_input_validation(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'crawl';p.write_text((json.dumps({'url':URL('x'),'status':200})+'\n')*2)
            with self.assertRaisesRegex(ValueError,'repeated URL'):load(p)
            p.write_text(json.dumps({URL('x'):'/missing'}))
            with self.assertRaises(ValueError):policy(p)


def demo(folder):
    folder.mkdir(parents=True,exist_ok=True)
    script=Path(__file__).with_name('canonical_cluster_review.py')
    for key,fixed in [('before',False),('after',True)]:
        p=folder/(key+'.jsonl');plan=fixture(p,fixed);cfg=folder/(key+'-plan.json');cfg.write_text(json.dumps(plan),encoding='utf-8')
        subprocess.run([sys.executable,str(script),str(p),'--plan',str(cfg),'--json',str(folder/(key+'.json')),'--html',str(folder/(key+'.html'))],check=True)

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--demo':demo(Path(sys.argv[2]))
    else:unittest.main()
