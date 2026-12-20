# SPDX-License-Identifier: MIT
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from internal_link_planner import main, normal, plan, read_crawl, site

ROOT='https://trailfield.example/'

def row(url,title,links=(),**kw):
    return {'url':ROOT+url,'title':title,'h1':title,'status':200,
            'links_url':'@@'.join(links),'links_nofollow':'@@'.join('False' for _ in links),**kw}


def samples(repaired=False):
    return [row('','Trailfield',('/guides/boots/','/gear/boots/','/news/','/clearance/','/guides/repair/')),
        row('guides/boots/','Boot care and cleaning guide',('/gear/boots/','/guides/repair/',*(['/guides/cleaning/'] if repaired else []))),
        row('gear/boots/','Trail boots gear',('/guides/boots/',)),
        row('news/','Store announcements'),
        row('guides/repair/','Boot repair and gear care',('/gear/boots/',)),
        row('guides/cleaning/','Boot cleaning supplies and care',('/guides/boots/',)),
        row('promo/returning/','Boot club newsletter',('/promo/club/',)),
        row('promo/club/','Boot club offers',('/promo/returning/',)),
        row('clearance/','Bookkeeping clearance',meta_robots='noindex'),
        row('boot-copy/','Boot Duplicate',canonical='/gear/boots/'),
        row('retired/','Retired',status=404),
        {'url':'https://elsewhere.example/news','title':'External','status':200}]


def capture(path,samples):
    path.write_text(''.join(json.dumps(x)+'\n' for x in samples),encoding='utf8');return path


def demo(work):
    work.mkdir(parents=True,exist_ok=True)
    reports={}
    for label,state in [('initial',False),('after-link',True)]:
        crawl=capture(work/f'{label}.jsonl',samples(state));out=work/f'{label}.json'
        assert main([str(crawl),'--entry',ROOT,'--per-target','2','--limit','3','--json',str(out),'--html',str(work/f'{label}.html')])==0
        reports[label]=json.loads(out.read_text(encoding='utf8'))
    return reports


class PlannerTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
    def read(self,rows):return read_crawl(capture(self.root/'crawl.jsonl',rows),site(ROOT))
    def test_ranked_capture_and_improved_recrawl(self):
        r=demo(self.root)
        before,after=r['initial'],r['after-link'];self.assertEqual((before['eligible_count'],before['reachable_count'],before['orphan_count'],before['unreachable_count'],before['excluded_count'],before['off_origin_ignored']),(8,5,1,3,3,1))
        target=next(x for x in before['findings'] if x['url'].endswith('/cleaning/'))
        self.assertEqual(target['state'],'No inbound links');self.assertTrue(target['candidates'][0]['from'].endswith('/guides/boots/'));self.assertIn('cleaning',target['candidates'][0]['terms'])
        self.assertEqual((after['reachable_count'],after['orphan_count'],after['unreachable_count']),(6,0,2))
        self.assertTrue(any(x['state']=='Unreachable from entry' for x in after['findings']))
    def test_nofollow_sources_and_edges_not_suggested_again(self):
        rows=[row('','Home',('/a/','/b/')),
              row('a/','Boot cleaning',('/c/',),links_nofollow='True'),row('b/','Boot cleaning',meta_robots='nofollow'),row('c/','Boot cleaning')]
        pages,_=self.read(rows);report=plan(pages,ROOT); target=next(x for x in report['findings'] if x['url'].endswith('/c/'))
        self.assertEqual(target['inbound_count'],0);self.assertEqual(target['candidates'],[])
    def test_duplicate_and_misaligned_link_data_rejected(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):self.read([row('','A'),row('','B')])
        with self.assertRaisesRegex(ValueError,'misaligned'):self.read([row('','A',('/a/','/b/'),links_nofollow='False')])
    def test_normalization_keeps_query_and_scope(self):
        self.assertEqual(normal('https://Trailfield.example:443/A?q=1#heading'),'https://trailfield.example/A?q=1')
        self.assertIsNone(normal('javascript:alert(1)',ROOT));self.assertIsNone(normal('https://user@trailfield.example/'))
        pages,_=self.read([row('','Entry',('/a?q=1',)),row('a?q=1','Item query'),row('a','Item without query')]);result=plan(pages,ROOT)
        self.assertEqual(result['reachable_count'],2);self.assertEqual(result['orphan_count'],1)
    def test_eligibility_uses_response_not_request_headers(self):
        rows=[row('', 'Entry', ('/page','/image','/blocked','/invalid')),
              row('page','HTML content', **{'request_headers_content-type':'application/json',
                  'request_headers_x-robots-tag':'noindex', 'resp_headers_content-type':'Text/HTML; charset=UTF-8'}),
              row('image','Non-HTML response', **{'request_headers_content-type':'text/html',
                  'resp_headers_content-type':'image/png'}),
              row('blocked','Robots blocked', **{'resp_headers_x-robots-tag':'noindex'}),
              row('invalid','Misleading subtype', **{'resp_headers_content-type':'application/not-text/html'})]
        pages,_=self.read(rows)
        self.assertEqual({url for url,page in pages.items() if page['eligible']}, {ROOT,ROOT+'page'})
        self.assertEqual(plan(pages,ROOT)['reachable_count'],2)

    def test_xhtml_and_response_header_precedence(self):
        rows=[row('', 'Entry', ('/doc',)),row('doc','XHTML', **{'content_type':'application/json',
              'RESP_HEADERS_CONTENT-TYPE':'Application/XHTML+XML; charset=UTF-8'})]
        pages,_=self.read(rows)
        self.assertEqual(plan(pages, ROOT)['reachable_count'],2)

    def test_absent_entry_and_output_overwrite_guard(self):
        crawl=capture(self.root/'crawl.jsonl',[row('alternate','No home')]);data=crawl.read_bytes()
        with self.assertRaises(SystemExit) as e:main([str(crawl),'--entry',ROOT,'--html',str(crawl)])
        self.assertEqual(e.exception.code,2);self.assertEqual(crawl.read_bytes(),data)
        with self.assertRaises(ValueError):plan(read_crawl(crawl,site(ROOT))[0],ROOT)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--demo',type=Path);a=p.parse_args()
    if a.demo:demo(a.demo)
    else:unittest.main(argv=['internal_link_planner_test.py'])
