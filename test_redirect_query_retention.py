# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from redirect_query_retention import audit,compare


def example(folder):
    folder.mkdir(parents=True,exist_ok=True)
    seed={'start':'https://shop.example/old?filter=red+oak&filter=white&ref=campaign-demo','keep':['filter'],'drop':['ref']}
    rows=[dict(seed,code='BEFORE',hops=[{'status':301,'location':'/new?filter=white&ref=campaign-demo'},{'status':200}]),
          dict(seed,code='CORRECTED',hops=[{'status':301,'location':'/new?filter=white&filter=red%20oak'},{'status':200}]),
          dict(seed,code='PARTIAL',hops=[{'status':302,'location':'/new?filter=white&filter=red%20oak'},{'status':503}])]
    path=folder/'sample.json';path.write_text(json.dumps(rows,indent=2),encoding='utf-8');return path

class RedirectReview(unittest.TestCase):
    def test_equivalent_values_and_reordered_duplicates(self):
        self.assertEqual(compare('https://a.example/?x=a+b&x=b&x=', 'https://a.example/?x=&x=b&x=a%20b', ['x'], []),[])
        self.assertEqual(compare('https://a.example/?x=a&x=a', 'https://a.example/?x=a', ['x'], [])[0]['missing_values'],1)
    def test_malformed_and_partial_are_not_passes(self):
        a=audit({'code':'BAD','start':'https://a.example/?x=1','keep':['x'],'hops':[{'status':301,'location':'/?x=%GG'},{'status':200}]})
        self.assertEqual(a['verdict'],'unknown');self.assertIn('Unusable',a['hops'][0]['reason'])
    def test_no_redirect_is_not_a_pass(self):
        a=audit({"code":"DIRECT", "start":"https://a.example/?x=1", "hops":[{"status":200}]})
        self.assertEqual((a["state"],a["verdict"]),("no_redirect_observed","unknown"))
    def test_explicit_empty_query_clears_without_queryless_fragment_inheritance(self):
        for location in ('?', '?#tail', '/old?', '//a.example/old?'):
            a=audit({'code':'CLEAR','start':'https://a.example/old?ref=demo','drop':['ref'],'hops':[{'status':302,'location':location},{'status':200}]})
            self.assertEqual((a['state'],a['verdict']),('complete','pass'))
        a=audit({'code':'KEEP','start':'https://a.example/old?x=1','keep':['x'],'hops':[{'status':302,'location':'?'},{'status':200}]})
        self.assertEqual(a['hops'][0]['issues'][0]['missing_values'],1)
    def test_fragment_only_repeat_is_loop(self):
        a=audit({'code':'LOOP','start':'https://a.example/?x=1','hops':[{'status':301,'location':'#note'}]})
        self.assertEqual((a['state'],a['verdict']),('loop','unknown'))
    def test_first_hop_issue_survives_subsequent_recovery(self):
        a=audit({'code':'HOP','start':'https://a.example/?x=1','keep':['x'],'hops':[{'status':302,'location':'/mid'},{'status':301,'location':'/end?x=1'},{'status':200}]})
        self.assertEqual((a['state'],a['finding_count']),('complete',1))
    def test_offline_cli_reports_without_values(self):
        with TemporaryDirectory() as tmp:
            path=example(Path(tmp));cmd=Path(__file__).with_name('redirect_query_retention.py');out=subprocess.check_output([sys.executable,str(cmd),str(path)])
            self.assertNotIn(b'campaign-demo',out);self.assertEqual([r['verdict'] for r in json.loads(out)],['issues observed','pass','unknown'])

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--example':example(Path(sys.argv[2]))
    else:unittest.main()
