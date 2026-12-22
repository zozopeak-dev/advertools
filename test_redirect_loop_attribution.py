import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from redirect_loop_attribution import address, graph, review

H='https://example.test'
def response(path,status,location=None):return {'url':H+path,'status':status,'location':location}


class RedirectTests(unittest.TestCase):
    def test_members_inbound_and_hops_are_distinct(self):
        rows=[response('/a',301,'/b#part'),response('/b',302,'/a'),response('/start',301,'/entry'),response('/entry',307,'/a')]
        r=review({'observations':list(reversed(rows))})
        self.assertEqual(r['loops'],[{'members':[H+'/a',H+'/b'],'inbound':[H+'/entry',H+'/start']}]);self.assertEqual(r['outcomes'][H+'/start']['hops_to_outcome'],2)
        self.assertEqual(r['outcomes'][H+'/b']['state'],'loop_member')

    def test_unknown_conflict_and_observed_404_separate(self):
        rows=[response('/a',302,'/gone'),response('/gone',404),response('/lost',302,'/uncaptured'),response('/fragile',503),response('/conflict',301,'/a'),response('/conflict',301,'/different')]
        r=review({'observations':rows+rows})['outcomes']
        self.assertEqual([r[H+p]['state'] for p in ['/a','/lost','/fragile','/conflict']],['observed_not_found','uncaptured_target','capture_unavailable','conflicting_capture'])

    def test_proposal_requires_observed_terminal_and_does_not_change_baseline(self):
        rows=[response('/a',301,'/b'),response('/b',301,'/a'),response('/home',200),response('/entry',302,'/a')]
        proposals=[{'label':'replace a','source':H+'/a','target':H+'/home'},{'label':'unknown target','source':H+'/b','target':H+'/missing'}]
        r=review({'observations':rows,'proposals':proposals});p=r['proposals']
        self.assertEqual(p['replace a']['loop_affected_seeds_resolved'],[H+'/a',H+'/b',H+'/entry']);self.assertEqual(p['replace a']['remaining_loop_count'],0)
        self.assertEqual(p['unknown target']['state'],'unsupported_change');self.assertEqual(len(r['loops']),1)

    def test_normalization_keeps_query_order_and_invalid_locations_do_not_hide_other_paths(self):
        self.assertEqual(address(' HTTPS://EXAMPLE.TEST:443?b=2&a=1#top '),H+'/?b=2&a=1')
        r=graph([response('/bad',301,'https://[broken/'),response('/good',301,'?v=2')])
        self.assertEqual(r[H+'/bad'],('invalid_location',None));self.assertEqual(r[H+'/good'],('edge',H+'/good?v=2'))

    def test_explicit_empty_query_does_not_retain_base_query(self):
        rows=[response('/view?r=1',302,'?#top'),response('/view',200)]
        result=review({'observations':rows})
        self.assertEqual(result['outcomes'][H+'/view?r=1'],{'state':'terminal','hops_to_outcome':1,'destination':H+'/view'})

    def test_observed_loop_inside_unseeded_path_and_self_loop(self):
        rows=[response('/x',302,'/x#fragment'),response('/s',302,'/x')]
        r=review({'observations':rows,'seeds':[H+'/s']});self.assertEqual(r['loops'],[{'members':[H+'/x'],'inbound':[H+'/s']}]);self.assertEqual(len(r['outcomes']),1)

    def test_strict_cli_reads_saved_observations(self):
        with TemporaryDirectory() as temp:
            f=Path(temp)/'manifest.json';f.write_text(json.dumps({'observations':[response('/x',308,'/x')]}));script=Path(__file__).with_name('redirect_loop_attribution.py')
            p=subprocess.run([sys.executable,str(script),str(f),'--strict'],capture_output=True,text=True);self.assertEqual(p.returncode,2);self.assertEqual(json.loads(p.stdout)['counts'],{'loop_member':1})


if __name__=='__main__':unittest.main()
