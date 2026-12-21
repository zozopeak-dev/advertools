# SPDX-License-Identifier: MIT
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import unittest
from pagination_coverage_qa import identify,run

URLS=['https://shop.example/chairs'+(f'?page={i}' if i>1 else '') for i in range(1,5)]


def example(root):
    root.mkdir(parents=True,exist_ok=True)
    for key, graph in {
        'before':[['?page=3','?page=3#bottom'],['?page=3'],[],None],
        'after':[['?page=2'],['?page=3'],['?page=4'],None],
        'verified':[['?page=2'],['?page=3'],['?page=4'],[]],
    }.items():
        rows=[]
        for idx,(url,links) in enumerate(zip(URLS,graph),1):
            path=f'{key}-{idx}.html';rows.append(dict(url=url,status=200 if links is not None else 503,html=path))
            if links is not None:
                markup=''.join(f'<a rel="next" href="{link}">Next</a>' for link in links)
                (root/path).write_text('<!doctype html><main>'+markup+'</main>',encoding='utf-8')
        (root/f'{key}.json').write_text(json.dumps({'chairs':rows},indent=2),encoding='utf8')


class Pagination(unittest.TestCase):
    def test_known_skip_and_repeat_and_missing(self):
        a,b,c,d=URLS; out=identify([(a,[c,c]),(b,[c]),(c,[]),(d,None)])
        self.assertEqual(out['known_reached'],2)
        self.assertEqual(out['summary'],dict(missing_expected_next=2,orphan_in_capture=2,repeated_target=1,skipped_pages=1,unknown_capture=1))
        self.assertIn(dict(kind='skipped_pages',source=a,target=c,skipped=[b]),out['issues'])

    def test_reached_unknown_keeps_other_reachability_unknown(self):
        a,b,c,d=URLS;out=identify([(a,[b]),(b,None),(c,[d]),(d,[])])
        self.assertEqual(out['unknown_frontier'],[b]);self.assertEqual(out['summary'],dict(unknown_capture=1,reachability_unknown=2))

    def test_cycles_terminate_and_dont_hide_unknown(self):
        a,b,c,d=URLS;out=identify([(a,[a,b]),(b,[a,c,'https://unknown.example']), (c,[d]),(d,None)])
        self.assertEqual(out['known_reached'],4)
        self.assertEqual(out['summary'],dict(backward_next=1,outside_plan=1,self_link=1,unknown_capture=1))

    def test_empty_capture_and_outside_dir_are_unknown(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);example(root);(root/'after-2.html').write_text('')
            p=root/'after.json'; rows=json.loads(p.read_text());rows['chairs'][2]['html']='../other.html';p.write_text(json.dumps(rows))
            out=run(p)['chairs'];self.assertEqual(out['unknown_frontier'],[URLS[1]]);self.assertEqual(out['summary']['unknown_capture'],3)

    def test_bad_targets_do_not_discard_other_valid_edges(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);example(root)
            (root/'verified-1.html').write_text('<a rel="next" href="http://[">Invalid</a><a rel="next" href="mailto:none@example.invalid">Nonweb</a><a rel="next" href="?page=2">Valid</a>')
            out=run(root/'verified.json')['chairs']
            self.assertEqual(out['known_reached'],4)
            self.assertEqual(out['unknown_frontier'],[])
            self.assertEqual(out['issues'],[dict(kind='invalid_next_target',source=URLS[0],count=2)])

    def test_cli_uses_local_html_and_preserves_query_links(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);example(root)
            def audit(name):
                cli=Path(__file__).with_name('pagination_coverage_qa.py')
                return json.loads(subprocess.check_output([sys.executable,str(cli),str(root/f'{name}.json')]))['chairs']
            self.assertEqual(audit('before')['summary']['repeated_target'],1)
            self.assertEqual(audit('after')['summary'],{'unknown_capture':1})
            self.assertEqual(audit('verified')['summary'],{})


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--example':example(Path(sys.argv[2]))
    else:unittest.main()
