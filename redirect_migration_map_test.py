# SPDX-License-Identifier: MIT
import csv,json,sys,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from redirect_migration_map import audit,captures,expected,main,normalize

OLD='https://old.example/'
NEW='https://shop.example/'
MAP={OLD+k:NEW+k for k in ('boots','coats','packs','hats')}

def row(*path,reasons=None,status=200):
    r={'url':path[-1],'redirect_urls':'@@'.join(path[:-1]),'redirect_times':len(path)-1,'redirect_reasons':'@@'.join(reasons if reasons is not None else ['301']*(len(path)-1))}
    return dict(r,status=status) if status is not None else dict(r,errors='synthetic crawl did not finish')

def save(path,rows):path.write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf8');return path

def demo(work):
    work.mkdir(parents=True,exist_ok=True);p=work/'map.csv'
    with p.open('w',newline='') as f:w=csv.writer(f);w.writerow(('source','expected'));w.writerows(MAP.items())
    bad=[row(OLD+'boots',OLD+'old-sale',NEW+'clearance',reasons=['301','302']),row(OLD+'coats',NEW+'coats',status=404),row(OLD+'packs',OLD+'old-bags',OLD+'packs',status=None)]
    good=[row(a,b) for a,b in MAP.items()]
    for key,data,code in [('review',bad,1),('fixed',good,0)]:
        crawl=save(work/f'{key}.jsonl',data);assert main([str(p),str(crawl),'--strict','--html',str(work/f'{key}.html'),'--json',str(work/f'{key}-report.json')])==code

class TestMap(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup);self.d=Path(t.name)
    def report(self,rows,strict=False):return audit(MAP,captures(save(self.d/'crawl',rows)),strict=strict)
    def test_demo(self):
        demo(self.d);b=json.loads((self.d/'review-report.json').read_text());g=json.loads((self.d/'fixed-report.json').read_text());self.assertEqual(b['counts'],{'blocker':3,'warning':3,'unknown':2});self.assertEqual(g['verified_clean'],4)
    def test_dedup_conflicting_and_same_url(self):
        a=OLD+'boots';b=NEW+'boots';one=row(a,b);r=self.report([one,one,row(a,NEW+'other')]);self.assertEqual([x['code'] for x in r['rows'][0]['issues']],['conflict']);self.assertEqual(len(r['rows'][0]['observations']),2);self.assertTrue(audit({b:b},captures(save(self.d/'direct',[row(b)])))['passed'])
    def test_query_scope_and_invalid_url(self):
        self.assertEqual(normalize('https://Shop.example:443/boots?q=4'),'https://shop.example/boots?q=4')
        for bad in ('https://a:b@host.example/','https://host.example/a#b','//host.example','https://host.example/b b'):
            with self.assertRaises(ValueError):normalize(bad)
    def test_unfinished_path_is_unknown_not_wrong_destination(self):
        report=self.report([row(OLD+'boots',OLD+'next',status=None)]);self.assertEqual([u['code'] for u in report['rows'][0]['issues']],['crawl_error']);self.assertTrue(report['passed']);self.assertFalse(self.report([],True)['passed'])
    def test_meta_refresh_and_count_alignment(self):
        a,b=OLD+'boots',NEW+'boots';r=self.report([row(a,b,reasons=['meta refresh'])]);self.assertEqual([q['code'] for q in r['rows'][0]['issues']],['not_permanent'])
        bad=row(a,b);bad['redirect_times']=2
        with self.assertRaisesRegex(ValueError,'do not agree'):captures(save(self.d/'bad',[bad]))
    def test_map_duplicates_and_input_overwrite(self):
        p=self.d/'map';p.write_text(f'source,expected\n{OLD}boots,{NEW}boots\n{OLD}boots,{NEW}coats\n')
        with self.assertRaisesRegex(ValueError,'repeated'):expected(p)
        before=p.read_bytes()
        with self.assertRaises(SystemExit) as e:main([str(p),str(self.d/'crawl'),'--json',str(p)])
        self.assertEqual(e.exception.code,2);self.assertEqual(p.read_bytes(),before)

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--demo':demo(Path(sys.argv[2]))
    else:unittest.main()
