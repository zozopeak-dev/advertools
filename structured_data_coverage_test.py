# SPDX-License-Identifier: MIT
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from structured_data_coverage import compare,load,main,page,rulefile,scripts

RULES={'Product':['name','offers.price'],'Article':['headline','author.name']}
BASE='https://trailfield.example/'
PROD={'@type':'Product','name':'Trail boots @@ winter','offers':{'price':0}}
ARTICLE={'@type':'https://schema.org/Article','headline':'Field guide','author':[{'name':'Studio'}]}

def script(text):return '<script type="application/ld+json">'+text+'</script>'
def wrapped(*blocks):return '@@'.join(script(json.dumps(x,ensure_ascii=False) if not isinstance(x,str) else x) for x in blocks)
def row(path,value,**other):return {'url':BASE+path,'status':200,'schema_nodes':value,**other}
def save(p,rows):p.write_text(''.join(json.dumps(r)+'\n' for r in rows));return p


def demo(folder):
    folder.mkdir(parents=True,exist_ok=True);rules=folder/'rules.json';rules.write_text(json.dumps(RULES))
    before=[row('gear/boots',wrapped({'@graph':[PROD]})),row('gear/poles',wrapped(PROD)),row('guide/boots',wrapped(ARTICLE)),row('guide/poles',wrapped(ARTICLE)),row('guide/retired',wrapped(ARTICLE))]
    bad=[row('gear/boots',wrapped({'@type':'Product','name':'Trail boots'})),row('gear/poles',[]),row('guide/boots',wrapped('{"@type":')),row('guide/poles',wrapped(ARTICLE)),row('guide/new',wrapped(ARTICLE))]
    fixed=[row('gear/boots',wrapped(PROD)),row('gear/poles',wrapped(PROD)),row('guide/boots',wrapped(ARTICLE)),row('guide/poles',wrapped(ARTICLE)),row('guide/new',wrapped(ARTICLE))]
    baseline=save(folder/'baseline.jsonl',before)
    for file,rows,code in [('review',bad,1),('restored',fixed,0)]:
        current=save(folder/f'{file}.jsonl',rows);assert main([str(baseline),str(current),str(rules),'--strict','--html',str(folder/f'{file}.html'),'--json',str(folder/f'{file}-report.json')])==code


class Coverage(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup);self.p=Path(t.name)
    def result(self,a,b,strict=False):return compare(load(save(self.p/'before.jsonl',a),RULES),load(save(self.p/'after.jsonl',b),RULES),RULES,strict)
    def test_paired_complete_scripts_dot_paths_arrays_and_numeric_zero(self):
        raw=wrapped({'@graph':[PROD,ARTICLE]}, {'@type':['Other','Product'],'name':'Another product'})
        self.assertEqual(len(scripts(raw)),2);v,err=page(raw,RULES);self.assertEqual(err,0);self.assertEqual(v['Product']['fields'],{'name','offers.price'});self.assertTrue(v['Product']['complete']);self.assertTrue(v['Article']['complete'])
    def test_does_not_merge_incomplete_objects(self):
        aft=wrapped([{'@type':'Product','name':'Trail boots'},{'@type':'Product','offers':{'price':0}}]);r=self.result([row('gear/boots',wrapped(PROD))],[row('gear/boots',aft)]);self.assertEqual([x['code'] for x in r['findings']],['cohesion_lost'])
    def test_parse_errors_excluded_from_regression_denominator(self):
        r=self.result([row('gear/boots',wrapped(PROD))],[row('gear/boots',wrapped(PROD,'{"@type":'))]);self.assertEqual((r['compared'],r['losses'],r['current_script_errors'],r['excluded_pairs']),(0,0,1,1));self.assertTrue(r['passed'])
        strict=self.result([row('gear/boots',wrapped(PROD))],[row('gear/boots',wrapped('{"@type":'))],True);self.assertFalse(strict['passed'])
        values,errs=page(['{"@type":"Product","name":"dupe","name":"again"}','{"@type":"Product","name":NaN}'],RULES);self.assertEqual((values,errs),({},2))
    def test_http_and_template_changes_and_unmatched(self):
        r=self.result([row('a',wrapped(PROD),template='gear'),row('old',wrapped(PROD))],[{'url':BASE+'a','status':404,'schema_nodes':[],'template':'new-template'},row('new',wrapped(PROD))]);self.assertEqual(r['losses'],0);self.assertEqual(r['baseline_only'],[BASE+'old']);self.assertTrue({'template_changed','http_excluded'}<={x['code'] for x in r['findings']})
    def test_omitted_capture_distinct_from_observed_empty(self):
        source=[row('known',wrapped(PROD)),row('unavailable',wrapped(PROD)),row('empty',wrapped(PROD))]
        after=[row('known',wrapped(PROD)),{'url':BASE+'unavailable','status':200},row('empty',[])]
        result=self.result(source,after,True)
        self.assertEqual((result['compared'],result['losses'],result['excluded_pairs']),(2,1,1))
        self.assertEqual([(r['url'],r['code']) for r in result['findings']],
                         [(BASE+'empty','type_lost'),(BASE+'unavailable','capture_missing')])
        still_unknown=self.result(source,after[:2]+[row('empty',wrapped(PROD))],True)
        self.assertFalse(still_unknown['passed'])
        self.assertEqual(still_unknown['losses'],0)
        flipped=self.result(after,source,True)
        self.assertTrue(any(r['code']=='capture_missing' and 'baseline' in r['detail'] for r in flipped['findings']))
    def test_malformed_capture_and_no_overwriting(self):
        p=save(self.p/'crawl.jsonl',[{'url':BASE+'gear','status':200,'jsonld_@type':'Product'}]);
        with self.assertRaisesRegex(ValueError,'Re-export'):load(p,RULES)
        rule=self.p/'rules.json';rule.write_text('{"Product":["bad..path"]}')
        with self.assertRaises(ValueError):rulefile(rule)
        out=self.p/'valid.jsonl';original=save(out,[row('a',[])]).read_bytes()
        with self.assertRaises(SystemExit) as err:main([str(p),str(out),str(rule),'--html',str(out)])
        self.assertEqual(err.exception.code,2);self.assertEqual(out.read_bytes(),original)
    def test_reproducible_before_and_after_cli(self):
        demo(self.p);rx=lambda k:json.loads((self.p/f'{k}-report.json').read_text());r=rx('review');g=rx('restored')
        self.assertEqual((r['matched'],r['compared'],r['losses'],r['excluded_pairs']),(4,3,2,1));self.assertEqual({x['code'] for x in r['findings']},{'type_lost','field_lost','parse_unknown'});self.assertEqual((g['matched'],g['compared'],g['losses'],g['excluded_pairs']),(4,4,0,0))

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--demo':demo(Path(sys.argv[2]))
    else:unittest.main()
