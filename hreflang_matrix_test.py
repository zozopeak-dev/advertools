# SPDX-License-Identifier: MIT
from html import escape
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from hreflang_matrix import audit,load,locale,url,render,main

EN='https://trailfield.example/en/boots/'
AR='https://trailfield.example/ar/boots/'
FR='https://trailfield-ca.example/fr/boots/'
MISS='https://trailfield.example/it/boots/'


def tag(code,alt):return '<link rel="alternate" hreflang="'+escape(code,quote=True)+'"'+(' href="'+escape(alt,quote=True)+'"' if alt is not None else '')+'>'

def row(u,langs=(),status=200,**fields):return {'url':u,'status':status,'hreflang_nodes':'@@'.join(tag(c,a) for c,a in langs),**fields}

def save(path,rows):path.write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf-8');return path


def demo(folder):
    folder.mkdir(parents=True,exist_ok=True)
    linked=[('EN',EN),('ar',AR),('fr-ca',FR)]
    for key,cor in [('review',False),('corrected',True)]:
        local=save(folder/f'{key}-multilingual.jsonl',[row(EN,linked if cor else [*linked,('it',MISS)]),row(AR,linked if cor else [('ar',AR),('fr-CA',FR)])]);ca=save(folder/f'{key}-canada.jsonl',[row(FR,linked) if cor else row(FR,status=404)])
        assert main([str(local),str(ca),'--html',str(folder/f'{key}.html'),'--json',str(folder/f'{key}.json')])==(0 if cor else 1)


class Matrix(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.work=Path(tmp.name)
    def result(self,rows,strict=False):return audit(load([save(self.work/'crawl.jsonl',rows)]),strict)
    def test_dual_crawl_demo(self):
        demo(self.work);bad=json.loads((self.work/'review.json').read_text());good=json.loads((self.work/'corrected.json').read_text());self.assertEqual((bad['blockers'],bad['warnings']),(3,1));self.assertEqual((good['blockers'],good['warnings'],len(good['relations'])),(0,0,9))
        self.assertEqual({'self','reciprocal'}, {r['state'] for r in good['relations']});self.assertEqual({r['code'] for r in bad['issues']},{'target_status','no_return_link','target_uncaptured'})
    def test_pairing_fail_closed_and_missing_href(self):
        alt=save(self.work/'alt.jsonl',[{'url':EN,'status':200,'alt_href':EN,'alt_hreflang':'en'}])
        with self.assertRaisesRegex(ValueError,'do not pair'):load([alt])
        alt=save(alt,[row(EN,[('en',EN),('ar',None)])]);r=audit(load([alt]));self.assertEqual(r['issues'][0]['code'],'invalid_url')
        with self.assertRaisesRegex(ValueError,'split link'):load([save(alt,[row(EN,[('en',EN+'?q=@@')])])])
    def test_locale_and_url_normalization(self):
        self.assertEqual(locale('zH-hAnT-tW'),'zh-Hant-TW');self.assertEqual(locale('X-DEFAULT'),'x-default');self.assertIsNone(locale('en_US'));self.assertIsNone(url('//trailfield.example/path'));self.assertIsNone(url('https://user@trailfield.example/'));self.assertEqual(url('HTTPS://Example.test:443/?v=3'),'https://example.test/?v=3')
        a=EN+'?v=1&x=2';r=self.result([row(a,[('en',a),('x-default',a)])]);self.assertEqual(r['blockers'],0);self.assertIn('&amp;',render(r,10));self.assertEqual(len(r['relations']),2)
    def test_target_observability_canonical_and_reciprocal_locale(self):
        r=self.result([row(EN,[('en',EN),('ar',AR),('fr-ca',FR)]),row(AR,[('ar',AR),('fr',EN)]),row(FR,canonical=EN)])
        self.assertTrue({'return_locale_mismatch','target_canonical'}<={i['code'] for i in r['issues']})
        loose=self.result([row(EN,[('en',EN),('it',MISS)])]);strict=self.result([row(EN,[('en',EN),('it',MISS)])],True)
        self.assertTrue(loose['passed']);self.assertFalse(strict['passed']);self.assertEqual(loose['blockers'],0)
    def test_conflicts_and_repeated_codes(self):
        r=self.result([row(EN,[('en',EN),('en',EN),('EN',AR)]),row(AR,[('ar','path')])]);self.assertTrue({'conflicting_locale','duplicate_declaration','missing_self','invalid_url'}<={i['code'] for i in r['issues']})
    def test_x_default_does_not_substitute_for_a_language_return(self):
        r=self.result([row(EN,[('en',EN),('x-default',EN),('ar',AR)]),
                       row(AR,[('ar',AR),('x-default',EN)])])
        self.assertFalse(r['passed']);self.assertIn('return_locale_mismatch',{x['code'] for x in r['issues']})
        same_default=self.result([row(EN,[('x-default',EN),('ar',AR)]),row(AR,[('ar',AR),('x-default',EN)])])
        self.assertTrue(same_default['passed'])

    def test_malformed_canonical_is_reported_without_dropping_the_crawl(self):
        r=self.result([row(EN,[('en',EN),('ar',AR)]),
                       row(AR,[('ar',AR),('en',EN)],canonical='http://[broken')])
        self.assertEqual(r['captured_pages'],2)
        self.assertTrue({'target_canonical','source_canonical'}<={x['code'] for x in r['issues']})

    def test_refuses_output_overwrite_or_duplicate_capture(self):
        p=save(self.work/'only.jsonl',[row(EN,[('en',EN)])]);data=p.read_bytes()
        with self.assertRaises(SystemExit) as e:main([str(p),'--json',str(p)])
        self.assertEqual(e.exception.code,2);self.assertEqual(p.read_bytes(),data)
        with self.assertRaisesRegex(ValueError,'repeated'):load([p,p])

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--demo':demo(Path(sys.argv[2]))
    else:unittest.main()
