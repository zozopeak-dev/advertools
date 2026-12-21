# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from internal_link_attrition import extract,run,compare_cohort


def demo(root):
    root.mkdir(parents=True,exist_ok=True)
    page='https://store.example'
    samples={'old-main':['/help','/desk?color=oak','/obsolete#intro'], 'new-main':['/help','/desk?color=oak','/new-guide'],
             'old-topic':['/obsolete','/stable'], 'new-topic':['/stable'], 'old-support':['/help'], 'new-support':['/help']}
    for name, edges in samples.items():
        (root/f'{name}.html').write_text('<main>'+''.join(f'<a href="{v}">Item</a>' for v in edges)+'</main>',encoding='utf-8')
    def c(x):return {'status':200,'html':x+'.html'}
    manifest=[{'page':page+'/','before':c('old-main'),'after':c('new-main')},
              {'page':page+'/topics/','before':c('old-topic'),'after':c('new-topic')},
              {'page':page+'/support/','before':c('old-support'),'after':{'status':503}}]
    (root/'partial.json').write_text(json.dumps(manifest),encoding='utf-8')
    manifest[2]['after']=c('new-support');(root/'complete.json').write_text(json.dumps(manifest),encoding='utf-8')


class LinkAttrition(unittest.TestCase):
    def test_exact_origin_and_normalization_keep_queries(self):
        p='https://a.example/category/'
        x=extract(p,'<a href="../x?m=a#pill">A</a><a href="https://A.example:443/x?m=a#again">B</a><a href="http://a.example/"></a><a href="#self"></a><a href="http://["></a>')
        self.assertEqual(x,{'https://a.example/x?m=a'})
    def test_partial_and_complete_cohort(self):
        with TemporaryDirectory() as d:
            p=Path(d);demo(p);partial=run(p/'partial.json');complete=run(p/'complete.json')
            self.assertEqual((partial['lost_edges'],partial['comparable_pages']),(2,2))
            self.assertEqual(partial['targets_now_unobserved'][0]['state'],'zero_unverified')
            self.assertEqual((complete['lost_edges'],complete['added_edges']),(2,1))
            self.assertEqual(complete['targets_now_unobserved'][0]['state'],'lost_all_in_cohort')
    def test_known_after_even_if_baseline_missing_preserves_inlink(self):
        x=compare_cohort([('a',{'t'},set()),('b',None,{'t'})]);self.assertEqual(x['lost_edges'],1);self.assertEqual(x['targets_now_unobserved'],[])
    def test_invalid_or_duplicate_normalized_pages_rejected(self):
        with TemporaryDirectory() as td:
            p=Path(td)/'cohort.json';p.write_text('[{"page":"https://a.example"},{"page":"https://A.example:443/#self"}]')
            with self.assertRaisesRegex(ValueError,'distinct'):run(p)
    def test_cli_does_not_need_network(self):
        with TemporaryDirectory() as td:
            p=Path(td);demo(p);cli=Path(__file__).with_name('internal_link_attrition.py')
            data=json.loads(subprocess.check_output([sys.executable,str(cli),str(p/'complete.json')]))
            self.assertEqual(data['targets_now_unobserved'][0]['target'],'https://store.example/obsolete')

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--example':demo(Path(sys.argv[2]))
    else:unittest.main()
