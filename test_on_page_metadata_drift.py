# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from html import escape

from on_page_metadata_drift import compare, load, normalize, template

ROOT='https://fixture.invalid'
FIELDS=('title','meta_desc','h1')
RULES={'/products':'Product','/products/seasonal':'Seasonal','/help':'Help'}
EXCLUDE={ROOT+'/products/preview':'Editorial draft excluded from SEO review'}


def fixtures():
    from advertools.spider import SEOSitemapSpider
    from scrapy import Request
    from scrapy.http import HtmlResponse
    s=SEOSitemapSpider(ROOT,'False','fixture.invalid','None','None','None','None','{}','{}','{}','None','None')
    pages={
      '/products/amber':('Amber lamp','Amber wall lamp','Amber lamp'),
      '/products/blue':('Blue lamp','Blue desk lamp','Blue lamp'),
      '/products/seasonal/snow':('Snow lamp','Warm winter lighting','Snow lamp'),
      '/products/preview':('Temporary text','Skip draft','Preview'),
      '/help/shipping':('Shipping help','When orders arrive','Shipping'),
      '/help/returns':('Returns help','How returns work','Returns'),
      '/help/legacy':('Old help','Archived topic','Old topic'),
      '/help/fault':('Working before','Available guide','Guide')}
    changed={**pages,
      '/products/amber':('Outlet lamp','', 'Amber lamp'),
      '/products/blue':('OUTLET LAMP','Blue desk lamp','Blue lamp'),
      '/products/seasonal/snow':('Snow lamp','Warm winter lighting',['Snow lamp','Winter event']),
      '/products/preview':('Draft edited','','Another draft heading'),
      '/help/payment':('Payment help','Supported payment types','Payments'),
      '/help/shipping':('Shipping help','Expected shipping dates','Shipping')}
    del changed['/help/legacy']
    repaired={**changed,**{p:pages[p] for p in ('/products/amber','/products/blue','/products/seasonal/snow','/help/fault')}}
    def capture(source,fault=False):
        items=[]
        for path,(title,desc,heading) in source.items():
            headings=''.join(f'<h1>{escape(h)}</h1>' for h in (heading if isinstance(heading,list) else [heading]))
            body=f'<html><head><title>{escape(title)}</title><meta name="description" content="{escape(desc)}"></head><body>{headings}</body></html>'
            req=Request(ROOT+path)
            response=HtmlResponse(req.url,request=req,body=body.encode(),encoding='utf-8',status=503 if fault and path=='/help/fault' else 200)
            item=next(s.parse(response))
            items.append({k:v for k,v in item.items() if k in ('url','status',*FIELDS)})
        return items
    return capture(pages),capture(changed,True),capture(repaired)


def write(path,rows):
    path.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')


class Drift(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.crawls=fixtures()
    def trial(self,tmp):
        b=tmp/'baseline.jsonl';c=tmp/'current.jsonl';r=tmp/'repaired.jsonl'
        for p,rows in zip((b,c,r),self.crawls):write(p,rows)
        return load(b),load(c),load(r)
    def test_actual_spider_comparison(self):
        with TemporaryDirectory() as d:
            a,b,_=self.trial(Path(d));report=compare(a,b,RULES,EXCLUDE)
        self.assertEqual(report['summary'],{'baseline only':1,'changed':3,'compared':5,'current only':1,'duplicate groups new':1,'excluded':1,'missing':1,'multiple':1,'non-200':1})
        self.assertEqual(report['duplicate_groups'][0]['after'],[ROOT+'/products/amber',ROOT+'/products/blue'])
        self.assertEqual(report['templates']['Seasonal']['multiple'],1)
    def test_false_drift_repaired_and_coverage_remains(self):
        with TemporaryDirectory() as d:
            a,_,r=self.trial(Path(d));report=compare(a,r,RULES,EXCLUDE)
        self.assertEqual(report['summary'],{'baseline only':1,'changed':1,'compared':6,'current only':1,'excluded':1})
    def test_normalization_and_exact_path_boundaries(self):
        self.assertEqual(normalize('  Cafe\u0301 \n product  '),('Café product',))
        self.assertEqual(normalize('First@@Second'),('First','Second'))
        self.assertEqual(template(ROOT+'/products-old?x=1',RULES),'other')
        self.assertEqual(template(ROOT+'/products/seasonal/snow',RULES),'Seasonal')
    def test_duplicate_groups_stable_changed_and_cleared(self):
        def entry(v):return (200,{'title':(v,), 'meta_desc':('different '+v[0],), 'h1':()})
        a,b,c,d,e,f=[ROOT+'/'+key for key in 'abcdef']
        before={a:entry('T'),b:entry('t'),c:entry('Y'),d:entry('y'),e:entry('N'),f:entry('n')}
        after={a:entry('T'),b:entry('t'),c:entry('Y'),d:entry('non Y'),e:entry('N'),f:entry('Y')}
        kinds={g['match']:g['status'] for g in compare(before,after)['duplicate_groups'] if g['field']=='title'}
        self.assertEqual(kinds,{'t':'unchanged','y':'membership changed','n':'cleared'})
    def test_reject_duplicate_rows_invalid_values_and_unknown_exclusion(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'x.jsonl';duplicate=self.crawls[0][0]
            for rows in ([duplicate,duplicate],[dict(duplicate,status=True)],[dict(duplicate,meta_desc=['x'])],[dict(duplicate,url=ROOT+'/#x')]):
                write(p,rows)
                with self.assertRaises(ValueError):load(p)
        with self.assertRaises(ValueError):compare({}, {},exclude={ROOT+'/typo':'excluded'})
    def test_blank_duplicate_position_is_not_discarded(self):
        from advertools.spider import SEOSitemapSpider
        from scrapy import Request
        from scrapy.http import HtmlResponse
        u=ROOT+'/products/heron'; request=Request(u)
        spider=SEOSitemapSpider(ROOT,'False','fixture.invalid','None','None','None','None','{}','{}','{}','None','None')
        def crawl(body):
            row=next(spider.parse(HtmlResponse(u,request=request,body=body,encoding='utf-8')))
            return {u:(200,{name:normalize(row.get(name)) for name in FIELDS})}
        a=crawl(b'<title>Heron lamp</title><h1>Heron lamp</h1>')
        b=crawl(b'<title>Heron lamp</title><title> </title><h1>Heron lamp</h1>')
        data=compare(a,b)
        issue=[r for r in data['events'] if r['field']=='title']
        self.assertEqual([(r['kind'],r['after']) for r in issue],[('multiple',('Heron lamp',''))])
        self.assertEqual(normalize(' @@ '),())
        from on_page_metadata_drift import html_report
        self.assertIn('Heron lamp · [blank]',html_report(data))

    def test_absent_field_warns_and_html_escapes(self):
        u=ROOT+'/bad'; a={u:(200,{'title':('<script>alert(1)</script>',),'meta_desc':(), 'h1':('H',)})}
        data=compare(a,a,exclude={u:'<img src=x onerror=alert(1)>'})
        self.assertEqual(len(data['warnings']),6)
        from on_page_metadata_drift import html_report
        report=html_report(data)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;',report)
        self.assertNotIn('<img src=x onerror=alert(1)>',report)


def demo(folder):
    folder.mkdir(parents=True,exist_ok=True)
    for name,rows in zip(('baseline','current','repaired'),fixtures()):write(folder/(name+'.jsonl'),rows)
    cfg=folder/'config.json';cfg.write_text(json.dumps({'templates':RULES,'exclude':EXCLUDE}),encoding='utf-8')
    script=Path(__file__).with_name('on_page_metadata_drift.py')
    for name in ('current','repaired'):
        subprocess.run([sys.executable,str(script),str(folder/'baseline.jsonl'),str(folder/(name+'.jsonl')),'--config',str(cfg),'--html',str(folder/(name+'.html')),'--json',str(folder/(name+'.json'))],check=True)

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--demo':demo(Path(sys.argv[2]))
    else:unittest.main()
