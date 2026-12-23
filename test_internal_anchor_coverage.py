from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from internal_anchor_coverage import Snapshot,finding,inspect,key


class CoverageTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
    def snapshot(self,path,name,text=None):
        if text is not None:(self.root/name).write_text(text)
        return {'url':'https://fixture.test'+path,'html':name}
    def inspect(self,*rows):return inspect({'snapshots':rows},self.root)
    def test_missing_duplicate_unknown_legacy_and_case(self):
        a=self.snapshot('/start','a.html','<a href="/docs#Dup">d</a><a href="/docs#dup">m</a><a href="/absent#x">u</a><a href="/docs#ancien">l</a>');b=self.snapshot('/docs','b.html','<i id="Dup"></i><b id="Dup"></b><a name="ancien"></a>')
        got=self.inspect(a,b);self.assertEqual(got['counts'],{'duplicate_id_target':1,'legacy_anchor_found':1,'missing_fragment':1,'uncaptured_page':1});self.assertEqual(got['pages'][0]['duplicate_ids'],['Dup']);self.assertEqual(got['conclusion'],'findings')
    def test_first_base_and_raw_percent_decoding(self):
        a=self.snapshot('/a','a.html','<base href="/docs/"><base href="/else/"><a href="manual?lang=fr#caf%C3%A9">x</a><a href="manual?lang=fr#bad%ZZ">b</a><a href="manual?lang=fr#bad%FF">c</a>');b=self.snapshot('/docs/manual?lang=fr','b.html','<i id="café"></i>')
        got=self.inspect(a,b);self.assertEqual(got['counts'],{'id_found':1,'invalid_fragment_encoding':2});self.assertEqual(got['conclusion'],'incomplete')
    def test_template_and_cross_origin(self):
        a=self.snapshot('/','main.html','<template><template><i id="inside"></i><a href="#x">x</a></template></template><a href="#inside">y</a><a href="https://else.test/#x">z</a>')
        got=self.inspect(a);self.assertEqual(got['counts'],{'missing_fragment':1})
    def test_unreadable_and_uncaptured_are_separate(self):
        a=self.snapshot('/','main.html','<a href="/absent#a">a</a><a href="/unreadable#b">b</a>');b=self.snapshot('/unreadable','missing.html')
        got=self.inspect(a,b);self.assertEqual(got['counts'],{'snapshot_unavailable':1,'uncaptured_page':1});self.assertEqual(got['conclusion'],'incomplete')
    def test_unreferenced_duplicates_and_unsupported_fragments(self):
        a=self.snapshot('/','main.html','<p id="dupe"></p><b id="dupe"></b><a href="#:~:text=x">x</a><a href="#top">top</a><a href="#">empty</a>');got=self.inspect(a)
        self.assertEqual(got['counts'],{'top_navigation':2,'unsupported_text_fragment':1});self.assertEqual(got['conclusion'],'findings')
    def test_origin_and_path_constraints(self):
        self.assertEqual(key('HTTPS://FIXTURE.TEST:443#x'),'https://fixture.test/')
        self.assertEqual(key('https://fixture.test:444/page?q=1'),'https://fixture.test:444/page?q=1')
        with self.assertRaises(ValueError):self.inspect(self.snapshot('/','../file.html'))
        with self.assertRaises(ValueError):self.inspect(self.snapshot('/','a.html'),self.snapshot('/','b.html'))
