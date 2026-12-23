from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from hreflang_reciprocity_qa import inspect

BASE='https://fixture.test/'


def links(*entries):
    return ''.join(f'<link rel="alternate" hreflang="{locale}" href="{url}">' for locale,url in entries)


class HrefTests(unittest.TestCase):
    def setUp(self):
        td=TemporaryDirectory();self.addCleanup(td.cleanup);self.root=Path(td.name)
    def run_case(self,**docs):
        rows=[]
        for i,(path,html) in enumerate(docs.items()):
            filename=f'{i}.html';rows.append({'url':BASE+path,'html':filename});(self.root/filename).write_text(html)
        return inspect({'snapshots':rows},self.root)
    def states(self,r):return r['counts']
    def test_bidirectional_links_and_self(self):
        a=links(('en',BASE+'en'),('fr',BASE+'fr'));got=self.run_case(en='<head>'+a+'</head>',fr='<head>'+a+'</head>');self.assertEqual(self.states(got),{'reciprocal':2,'self_link':2});self.assertEqual(got['result'],'no_findings_in_captures')
    def test_missing_return_and_uncaptured_are_distinct(self):
        a=links(('en',BASE+'en'),('fr',BASE+'fr'),('es',BASE+'es'));b=links(('fr',BASE+'fr'));got=self.run_case(en='<head>'+a+'</head>',fr='<head>'+b+'</head>');self.assertEqual(self.states(got),{'missing_return':1,'self_link':2,'uncaptured_alternate':1})
    def test_conflicts_and_return_label_mismatch(self):
        a=links(('en',BASE+'en'),('fr',BASE+'fr'),('es',BASE+'es'),('ES',BASE+'else'));b=links(('fr',BASE+'fr'),('en',BASE+'else'));got=self.run_case(en='<head>'+a+'</head>',fr='<head>'+b+'</head>');self.assertEqual(self.states(got)['conflicting_locale_targets'],2);self.assertEqual(self.states(got)['mismatched_return'],1)
    def test_template_body_and_partial_are_not_authoritative(self):
        a=links(('en',BASE+'en'),('fr',BASE+'fr'));fake=links(('de',BASE+'fake'));got=self.run_case(en='<head>'+a+'<template>'+fake+'</template></head><body>'+fake+'</body>',fr='<head>'+a);self.assertEqual(self.states(got),{'alternate_head_unavailable':1,'self_link':1,'snapshot_head_unavailable':1})
    def test_unsupported_relative_and_x_default(self):
        a=links(('en',BASE+'en'),('x-default',BASE+'en'),('fr','/fr'));got=self.run_case(en='<head>'+a+'</head>');self.assertEqual(self.states(got),{'self_link':2,'unsupported_annotation':1});self.assertEqual(got['result'],'incomplete')
    def test_snapshot_path_boundary_and_no_annotations(self):
        with self.assertRaises(ValueError):inspect({'snapshots':[{'url':BASE,'html':'../outside'}]},self.root)
        self.assertEqual(self.run_case(en='<head></head>')['result'],'incomplete')
