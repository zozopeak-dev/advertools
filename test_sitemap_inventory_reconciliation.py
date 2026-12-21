# SPDX-License-Identifier: MIT
import csv
from html import escape
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sitemap_inventory_reconciliation import membership,observations,origin,reconcile,report

ROOT='https://fixture.invalid'
FOREIGN='https://outside.invalid/promo'
PROD=ROOT+'/products.xml'
HELP=ROOT+'/help.xml'


def fixtures(folder,variant):
    import pandas as pd
    from advertools.sitemaps import sitemap_to_df
    from advertools.spider import SEOSitemapSpider
    from scrapy import Request
    from scrapy.http import HtmlResponse
    fixed=variant=='fixed'
    products=['/shop/new','/shop/keep'] if fixed else ['/shop/old','/shop/gone','/shop/shared','/shop/keep']
    help_=['/help/guide','/help/check','/shop/shared','/help/faq'] if fixed else ['/help/guide','/help/check','/shop/shared']
    xml={name:('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join(f'<url><loc>{escape(ROOT+p)}</loc></url>' for p in paths)+'</urlset>').encode() for name,paths in [(PROD,products),(HELP,help_)]}
    def memory_only(req):return BytesIO(xml[req.full_url])
    with patch('advertools.sitemaps.urlopen',side_effect=memory_only):
        groups=pd.concat([sitemap_to_df(name) for name in (PROD,HELP)],ignore_index=True)
    # Add one repeated export row explicitly because the upstream XML parser deduplicates within a source file.
    if not fixed:groups=pd.concat([groups,groups[groups['loc']==ROOT+'/shop/keep']],ignore_index=True)
    sfile=folder/(variant+'-sitemaps.csv');groups[['loc','sitemap']].to_csv(sfile,index=False)
    spider=SEOSitemapSpider(ROOT,'False','fixture.invalid','None','None','None','None','{}','{}','{}','None','None')
    hits=[('/shop/keep',200,[]),('/shop/new',200,['/shop/old']),('/shop/gone',410,[]),('/shop/shared',200,[]),('/help/guide',200,[]),('/help/faq',200,[])]
    if fixed:hits+=[('/help/check',200,[])]
    crawls=[]
    for path,status,prior in hits:
        url=ROOT+path
        req=Request(url,meta={'redirect_urls':[ROOT+p for p in prior]} if prior else {})
        response=HtmlResponse(req.url,request=req,body=b'<title>Fixture</title><h1>Fixture</h1>',encoding='utf-8',status=status)
        item=next(spider.parse(response))
        crawls.append({k:item[k] for k in ('url','status','redirect_urls') if k in item})
    crawls.append({'url':FOREIGN,'status':200})
    cfile=folder/(variant+'-crawl.jsonl');cfile.write_text(''.join(json.dumps(r)+'\n' for r in crawls),encoding='utf-8')
    return sfile,cfile


class Inventory(unittest.TestCase):
    def test_actual_advertools_bad_export(self):
        with TemporaryDirectory() as t:
            s,c=fixtures(Path(t),'review');a=reconcile(membership(s),observations(c),{origin(ROOT)})
        count={'crawl only':2,'healthy':3,'not observed':1,'outside scope':1,'redirected':1,'repeated rows':1,'shared URLs':1,'sitemap URLs':6,'stale':1}
        self.assertEqual(a['summary'],count)
        rows={r['url']:r for r in a['rows']}
        self.assertEqual(rows[ROOT+'/shop/old']['note'],ROOT+'/shop/new (final HTTP 200)')
        self.assertEqual((rows[ROOT+'/shop/shared']['shared'],len(rows[ROOT+'/shop/shared']['sitemaps'])),(True,2))
        self.assertNotEqual(rows[ROOT+'/help/check']['kind'],rows[ROOT+'/shop/gone']['kind'])
    def test_reconciled_fixture(self):
        with TemporaryDirectory() as t:
            s,c=fixtures(Path(t),'fixed');a=reconcile(membership(s),observations(c),{origin(ROOT)})
        self.assertEqual(a['summary'],{'crawl only':2,'healthy':6,'outside scope':1,'sitemap URLs':6})
    def test_incompatible_observations_do_not_pick_a_winner(self):
        with TemporaryDirectory() as t:
            path=Path(t)/'crawl.jsonl';u=ROOT+'/a';v=ROOT+'/final'
            path.write_text('\n'.join(json.dumps(d) for d in [{'url':u,'status':200},{'url':v,'status':404,'redirect_urls':u}]))
            a=reconcile({u:{PROD:1}},observations(path),{origin(ROOT)})
        self.assertEqual(a['summary']['conflicting observations'],1)
    def test_error_and_direct_redirect_are_not_missing(self):
        with TemporaryDirectory() as t:
            path=Path(t)/'crawl.jsonl';a=ROOT+'/a';b=ROOT+'/b';c=ROOT+'/c'
            path.write_text('\n'.join(json.dumps(d) for d in [{'url':a,'status':None,'errors':'synthetic timeout'},{'url':b,'status':302}]))
            result=reconcile({u:{PROD:1} for u in (a,b,c)},observations(path),{origin(ROOT)})
        self.assertEqual(result['summary'],{'crawl error':1,'not observed':1,'redirect unresolved':1,'sitemap URLs':3})
    def test_reject_partial_or_malformed_exports(self):
        with TemporaryDirectory() as t:
            p=Path(t)/'site.csv';p.write_text('loc,sitemap,errors\n,'+PROD+',failed XML\n')
            with self.assertRaisesRegex(ValueError,'includes an error'):membership(p)
            p=Path(t)/'bad.jsonl';p.write_text(json.dumps({'url':ROOT+'/a','status':True}))
            with self.assertRaisesRegex(ValueError,'integer'):observations(p)
    def test_group_exact_paths_and_safe_render(self):
        u=ROOT+'/a?x=<tag>';v=ROOT+'/a?x=other'
        out=reconcile({u:{PROD:2}}, {v:{(v,200)}}, {origin(ROOT)})
        self.assertEqual(out['summary']['not observed'],1)
        self.assertEqual(out['summary']['repeated rows'],1)
        self.assertIn('&lt;tag&gt;',report(out));self.assertNotIn('<tag>',report(out))


def demo(folder):
    folder.mkdir(parents=True,exist_ok=True)
    cmd=str(Path(__file__).with_name('sitemap_inventory_reconciliation.py'))
    for variant in ('review','fixed'):
        s,c=fixtures(folder,variant)
        subprocess.run([sys.executable,cmd,str(s),str(c),'--origin',ROOT,'--html',str(folder/(variant+'.html')),'--json',str(folder/(variant+'.json'))],check=True)

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--demo':demo(Path(sys.argv[2]))
    else:unittest.main()
