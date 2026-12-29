"""Offline structural and mathematical tests; NOT RMC experimental results."""
from __future__ import annotations
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

EXPERIMENTS=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(EXPERIMENTS))
import common, a_profile, b_reuse, c_symbolic
from rebeca_planner import multiwait as mw, model as old, rmc

SCENARIOS=EXPERIMENTS/'scenarios'

class ScalabilityTest(unittest.TestCase):
    def test_candidate_check_counts_are_analytical_not_rmc(self):
        expected={'temporary':(7,2,5),'persistent':(13,4,9),'strict':(25,3,22)}
        for name,(naive,guided,pruned) in expected.items():
            with self.subTest(name=name):
                case,paths,max_wait=common.load_world(SCENARIOS/f'{name}.json')
                results=common.compute_reference(case,paths,max_wait)
                self.assertEqual(results['naive']['checks'],naive)
                self.assertEqual(results['exact']['checks'],naive)
                self.assertEqual(results['guided']['checks'],guided)
                self.assertEqual(results['guided']['pruned'],pruned)
                self.assertEqual(results['naive']['selected']['worst_case_goal_tick'],
                                 results['guided']['selected']['worst_case_goal_tick'])

    def test_exact_oracle_unsafe_cut_exhaustive_small_domain(self):
        for name in ('temporary','strict'):
            case,paths,max_wait=common.load_world(SCENARIOS/f'{name}.json')
            guides=[]
            for p in mw.ordered_candidates(paths,max_wait):
                v=mw.oracle_verifier(p,case)
                if 'witness' in v:
                    cut=mw.learn_cut(p,case,v['witness'],max_wait)
                    guides.append(cut)
                    self.assertTrue(cut.covers(p))
                if len(guides)>=20:break
            for c in guides:
                for p in mw.ordered_candidates(paths,max_wait):
                    if c.covers(p):
                        self.assertTrue(mw.analytical_unsafe(p,case))

    def test_symbolic_encoding_all_six_delays_and_residence(self):
        case,paths,max_wait=common.load_world(SCENARIOS/'strict.json')
        smt=c_symbolic.render_smt(case,paths,max_wait)
        self.assertIn('(minimize cost)',smt)
        self.assertIn('(declare-fun route () Int)',smt)
        # An obstacle at step 3 induces six arrival constraints (some duplicate for same sum).
        self.assertEqual(smt.count('(or (< (+ 3 w_2 w_3 '),6)
        self.assertEqual(smt.count('(or (> (+ 3 w_2 w_3 '),6)
        self.assertEqual(smt.count('(check-sat)'),1)

    def test_smt_parser_validations(self):
        good='sat\n((route 0)\n (cost 9)\n (w_2 0)\n (w_3 2)\n (w_4 0))\n'
        self.assertEqual(c_symbolic.parse_z3(good,4),('sat',
                        {'route':0,'cost':9,'w_2':0,'w_3':2,'w_4':0}))
        with self.assertRaises(ValueError):
            c_symbolic.parse_z3('sat\n((route 0))',4)
        self.assertEqual(c_symbolic.parse_z3('unsat\n',4),('unsat',None))

    def test_cache_integrity_satisfied_report_mock_structure(self):
        # Mock XML tests cache integrity, not a purported RMC execution.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);jar=root/'mock.jar';jar.write_bytes(b'unit-test-only-not-rmc')
            prop=root/'collision.property';prop.write_text(rmc.PROPERTY)
            case,paths,w=common.load_world(SCENARIOS/'temporary.json')
            p=mw.MultiWaitCandidate('direct',(0,2,0),tuple(paths[0]))
            source=mw.generate_model(p,case)
            cache=b_reuse.EvidenceCache(root/'cache',jar,prop,common.world_digest(case,paths,w))
            fake=root/'structural_unit_test.xml'
            fake.write_text('<model-checking-report><checked-property><result>satisfied</result>'
                            '</checked-property><system-info><reached-states>4</reached-states>'
                            '<reached-transitions>5</reached-transitions></system-info>'
                            '</model-checking-report>')
            cache.record(source,p,case,fake,1.0)
            r=cache.retrieve(source,p,case)
            self.assertTrue(r['from_cache']);self.assertEqual(r['rmc_result'],'satisfied')
            self.assertEqual(cache.validated_seed_cuts(case,paths,w)[0],[])
            jar.write_bytes(b'changed-fingerprint')
            cache2=b_reuse.EvidenceCache(root/'cache',jar,prop,common.world_digest(case,paths,w))
            self.assertIsNone(cache2.retrieve(source,p,case))
            # Detect corruption with the original jar fingerprint as well.
            jar.write_bytes(b'unit-test-only-not-rmc')
            (cache._checked_dir(source)/'out.xml').write_text('tampered')
            with self.assertRaises(b_reuse.CacheCorruption):cache.retrieve(source,p,case)

    def test_persistent_certificate_reparsed_and_seeded(self):
        # The XML is an explicitly constructed unit-test fixture, not an RMC measurement.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);jar=root/'mock.jar';jar.write_bytes(b'unit-test-only-not-rmc')
            prop=root/'collision.property';prop.write_text(rmc.PROPERTY)
            case,paths,w=common.load_world(SCENARIOS/'temporary.json')
            plan=mw.MultiWaitCandidate('direct',(0,0,0),tuple(paths[0]))
            source=mw.generate_model(plan,case)
            cache=b_reuse.EvidenceCache(root/'cache',jar,prop,common.world_digest(case,paths,w))
            def v(actor,name,value):
                return f'<rebec name="{actor}"><statevariables><variable name="{name}">{value}</variable></statevariables></rebec>'
            state=''.join((v('robot','Robot.x',3),v('robot','Robot.y',2),
                           v('robot','Robot.lastStep',3),v('robot','Robot.lastMoveTime',3),
                           v('sensor','Sensor.chosenDs',0),v('controller','Controller.chosenDa',0)))
            xml='<model-checking-report><checked-property><result>assertion failed</result><message>collisionFree</message></checked-property><system-info><reached-states>4</reached-states><reached-transitions>5</reached-transitions></system-info><counter-example-trace><state id="1">'+state+'</state><transition source="1" destination="assertion failed"><messageserver owner="field" title="CHECKPOSITION"/></transition></counter-example-trace></model-checking-report>'
            fake=root/'structural_unit_test.xml';fake.write_text(xml)
            cache.record(source,plan,case,fake,1.0)
            cuts,count=cache.validated_seed_cuts(case,paths,w)
            self.assertEqual(count,1)
            self.assertEqual(cuts[0].kind,'arrival_prefix')
            self.assertTrue(cuts[0].covers(plan))
            final=b_reuse.solve_reusing(case,paths,w,
                           lambda p:mw.oracle_verifier(p,case),cuts,1000)
            self.assertEqual(final['selected']['id'],'direct_w_0-2-0')
            self.assertEqual(final['checks'],1)

    def test_rmc_unavailable_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(FileNotFoundError):
                a_profile.run(SCENARIOS/'temporary.json',root/'a',root/'missing.jar',1,30,100,False)
            with self.assertRaises(FileNotFoundError):
                c_symbolic.run(SCENARIOS/'temporary.json',root/'c',None,None,30,
                               no_rmc=False,emit_only=False)

    def test_a_analytical_output_labeled(self):
        with tempfile.TemporaryDirectory() as d:
            result=a_profile.run(SCENARIOS/'temporary.json',Path(d),None,1,30,100,True)
            self.assertEqual(result['mode'],'ANALYTICAL_ONLY_NOT_RMC')
            self.assertIsNone(result['summary']['naive']['median_compilation_s'])
            self.assertEqual(result['summary']['guided']['median_checks'],2)

    def test_b_seeded_cuts_save_checks(self):
        case,paths,w=common.load_world(SCENARIOS/'temporary.json')
        original=mw.solve_guided(case,paths,w,lambda p:mw.oracle_verifier(p,case))
        p=next(mw.ordered_candidates(paths,w))
        cut=mw.learn_cut(p,case,mw.oracle_verifier(p,case)['witness'],w)
        result=b_reuse.solve_reusing(case,paths,w,lambda p:mw.oracle_verifier(p,case),[cut],10000)
        self.assertEqual(result['selected']['id'],original['selected']['id'])
        self.assertEqual(result['pruned'],6)
        self.assertEqual(result['checks'],1)

if __name__=='__main__':unittest.main()
