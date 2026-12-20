# SPDX-License-Identifier: MIT
import argparse
import csv
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from search_console_triage import Metric, compare, main, read_export, render


def export(path, rows, dimension):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow([dimension,'Clicks','Impressions','CTR','Position']);writer.writerows(rows)
    return path


def demo(directory):
    directory.mkdir(parents=True,exist_ok=True)
    # Fixtures are invented. Google Search Console was not contacted.
    common=[('winter boots',120,2000,'6%',5.9),('boot sizing chart',100,2500,'4%',6.1),
            ('waterproof boot care',40,500,'8%',4.4),('trail socks',10,120,'8.33%',11)]
    recent=[('winter boots',70,1100,'6.36%',8.2),('boot sizing chart',52,2600,'2%',6.3),
            ('waterproof boot care',45,800,'5.63%',4.3),('trail socks',12,125,'9.6%',10),
            ('hiking in snow',7,300,'2.33%',9.2)]
    paths=('/winter-boots/','/sizing/','/gear-care/','/trail-socks/','/snow-hiking/')
    lookup=dict(zip([r[0] for r in recent],paths))
    cls={}
    for dimension,label in [('Top queries','query'),('Top pages','page')]:
        tag=lambda r: r if label=='query' else ('https://trailfield.example'+lookup.get(r[0],'/promo-archive/'),*r[1:])
        before=export(directory/f'{label}-earlier.csv',[tag(r) for r in [*common,('discontinued winter kit',30,700,'4.29%',8.5)]],dimension)
        after=export(directory/f'{label}-recent.csv',[tag(r) for r in recent],dimension)
        html=directory/f'{label}-results.html'; result=directory/f'{label}-results.json'
        assert main([str(before),str(after),'--earlier-label','Earlier 28 days','--recent-label','Recent 28 days','--html',str(html),'--json',str(result)])==0
        cls[label]=json.loads(result.read_text(encoding='utf8'))
    return cls


class TriageTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)

    def test_demo_reproduces_both_dimensions(self):
        reports=demo(self.root)
        for dimension,r in reports.items():
            self.assertEqual(r['dimension'],dimension);self.assertEqual(r['matched_count'],4)
            self.assertEqual(r['previous_matched']['clicks'],270);self.assertEqual(r['current_matched']['clicks'],179)
            self.assertEqual([item['signal'] for item in r['findings']],['Visibility loss','CTR loss','CTR watch','Low volume'])
            self.assertEqual([len(r['prior_only']),len(r['current_only'])],[1,1]);self.assertIn('Search Console Opportunity', (self.root/f'{dimension}-results.html').read_text())

    def test_weighted_rates_and_components(self):
        m=lambda c,i:Metric(c,i,Decimal('5'))
        r=compare({'a':m(30,100),'b':m(10,900)},{'a':m(25,100),'b':m(5,900)},'query',minimum=50)
        self.assertEqual(r['previous_matched']['ctr_pct'],4.0);self.assertEqual(r['current_matched']['ctr_pct'],3.0)
        for row in r['findings']:
            self.assertAlmostEqual(row['impression_component']+row['ctr_component'],row['click_delta'],places=3)

    def test_rejects_wrong_dimension_and_duplicate_row(self):
        a=export(self.root/'q.csv',[('entry',1,20,'5%',5)],'Queries')
        b=export(self.root/'p.csv',[('entry',1,20,'5%',5)],'Top pages')
        with self.assertRaises(SystemExit) as raised:main([str(a),str(b)])
        self.assertEqual(raised.exception.code,2)
        export(a,[('entry',1,20,'5%',5),('entry',1,20,'5%',5)],'Queries')
        with self.assertRaisesRegex(ValueError,'duplicated'):read_export(a)

    def test_rejects_bad_counts_and_nonfinite_position(self):
        a=self.root/'q.csv'
        for c,i,p in [('1,00',190,5),(-1,20,1),(24,20,1),(1,20,'NaN'),(1,20,'')]:
            export(a,[('entry',c,i,'',p)],'Queries')
            with self.assertRaises(ValueError):read_export(a)

    def test_no_overlap_is_not_reported_as_zero_ctr(self):
        m=Metric(0,0,Decimal('0'))
        r=compare({'<i>only prior</i>':m},{'only recent':m},'query')
        self.assertEqual(r['matched_count'],0);self.assertIsNone(r['current_matched']['ctr_pct'])
        html=render(r,'<script>','recent',20)
        self.assertIn('&lt;script&gt;',html);self.assertNotIn('<script>',html);self.assertIn('No matching keys',html)

    def test_never_overwrites_inputs(self):
        p=export(self.root/'in.csv',[('q',1,2,'50%',7)],'Queries'); before=p.read_bytes()
        with self.assertRaises(SystemExit) as raised:main([str(p),str(p),'--json',str(p)])
        self.assertEqual(raised.exception.code,2);self.assertEqual(p.read_bytes(),before)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--demo',type=Path);a=p.parse_args()
    if a.demo:demo(a.demo)
    else:unittest.main(argv=['search_console_triage_test.py'])
