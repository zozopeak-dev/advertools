import contextlib,io,json,tempfile,unittest
from pathlib import Path
from indexability_evidence_matrix import inspect,main


class MatrixTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.row={'url':'https://sample.test/article','status':200,'media_type':'text/html','html':'capture.html','headers_complete':True}
    def put(self,markup): (self.root/'capture.html').write_text(markup,encoding='utf8')
    def page(self,**extra):return inspect({'captures':[self.row|extra]},self.root,'googlebot')['pages'][0]
    def test_scope_and_restrictive_precedence(self):
        self.put('<html><head><meta name="robots" content="all"><meta name="GoogleBot" content="NONE">'
                 '<meta name="otherbot" content="noindex"></head></html>')
        got=self.page(x_robots_tag=['all','googlebot-news: noindex']);self.assertEqual(got['state'],'noindex_declared')
        self.assertEqual(got['meta'],{'googlebot':['none'],'robots':['all']})
        self.assertEqual(got['headers'],{'global':['all']})
    def test_header_noindex_applies_without_saved_body(self):
        self.assertEqual(self.page(x_robots_tag=['googlebot: noindex, nofollow'])['state'],'noindex_declared')
        self.assertEqual(self.page(x_robots_tag=['otherbot: noindex'])['state'],'evidence_incomplete')
    def test_unknown_capture_and_status_are_separate(self):
        self.put('<head><meta name="robots" content="noindex">')
        self.assertEqual(self.page()['limits'],['head_incomplete'])
        for code,expected in ((503,'http_failure'),(302,'redirect_response'),(304,'cached_body_required'),(206,'unsupported_or_partial_response'),(204,'no_content_response'),(None,'response_unavailable')):
            self.assertEqual(self.page(status=code,x_robots_tag=['noindex'])['state'],expected)
    def test_nested_inert_head_and_body_noise_are_not_counted(self):
        self.put('<head><template><template><meta name="robots" content="noindex"></template></template></head>'
                 '<body><meta name="robots" content="none"></body>')
        self.assertEqual(self.page()['state'],'no_noindex_observed')
        self.assertEqual(self.page(headers_complete=False)['limits'],['headers_incomplete'])
    def test_non_html_time_rules_and_ambiguous_syntax(self):
        self.assertEqual(self.page(media_type='application/pdf')['state'],'no_noindex_observed')
        self.assertEqual(self.page(media_type='application/pdf',x_robots_tag=['noindex'])['state'],'noindex_declared')
        self.assertEqual(self.page(media_type='application/xhtml+xml')['limits'],['xhtml_not_evaluated'])
        self.assertEqual(self.page(media_type='application/pdf',x_robots_tag=['unavailable_after: 25 Jun 2030 15:00:00 GMT'])['limits'],['time_rule_not_evaluated'])
        self.assertEqual(self.page(media_type='application/pdf',x_robots_tag=['noindex nofollow'])['limits'],['ambiguous_directive_syntax'])
    def test_cli_does_not_convert_unknown_into_pass_evidence(self):
        self.put('<head><meta name="robots" content="noindex"></head>')
        m=self.root/'capture.json';m.write_text(json.dumps({'captures':[self.row]}))
        with contextlib.redirect_stdout(io.StringIO()) as p:
            self.assertEqual(main([str(m),'--strict']),2);self.assertEqual(json.loads(p.getvalue())['counts'],{'noindex_declared':1})
        self.put('<head>')
        with contextlib.redirect_stdout(io.StringIO()) as p:
            self.assertEqual(main([str(m),'--strict']),0);self.assertEqual(json.loads(p.getvalue())['counts'],{'evidence_incomplete':1})


class DuplicateMetaTests(unittest.TestCase):
    def test_content_duplicate_keeps_first_and_handles_case(self):
        from indexability_evidence_matrix import SavedHead
        for first,second in [('index','noindex'),('noindex','index')]:
            with self.subTest(first=first):
                parser=SavedHead('googlebot')
                parser.feed(f'<head><meta name=robots content={first} CONTENT={second}></head>')
                self.assertEqual(parser.tags,{'robots':{first}})
    def test_first_name_or_valueless_attribute_does_not_fall_through(self):
        from indexability_evidence_matrix import SavedHead
        cases=[('name=robots NAME=other content=noindex',{'robots':{'noindex'}}),
               ('name=other NAME=robots content=noindex',{}),
               ('name content=noindex NAME=robots',{}),
               ('name=robots content CONTENT=noindex',{'robots':set()})]
        for attrs,expected in cases:
            with self.subTest(attrs=attrs):
                parser=SavedHead('googlebot');parser.feed(f'<head><meta {attrs}></head>')
                self.assertEqual(parser.tags,expected)
