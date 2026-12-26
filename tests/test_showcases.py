"""Synthetic showcases: no Yahboom/ROS2/JAR required for tests."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rebeca_planner import model as m
from rebeca_planner.cli import load_configuration
from rebeca_planner.showcases import run_showcases, _staged_frames
from rebeca_planner.simulation import prepare

ROOT=Path(__file__).resolve().parents[1]

class ShowcaseTests(unittest.TestCase):
    def test_three_showcases_run_without_rmc(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'showcases'
            report=run_showcases(ROOT/'examples',out)
            self.assertEqual(report['mode'],'ANALYTICAL_ONLY_NOT_RMC')
            self.assertEqual(len(report['scenarios']),3)
            for name in ('timed','moving','discovery'):
                self.assertTrue((out/name/'simulation.html').is_file(),name)
                self.assertTrue((out/name/'simulation.json').is_file(),name)
            self.assertIn('ANALYTICAL_ONLY_NOT_RMC',(out/'index.html').read_text())
            staged=(out/'discovery'/'staged_replay.html').read_text()
            self.assertIn('Scripted unknown-obstacle replanning',staged)
            self.assertIn('id="play"',staged)
            doc=json.loads((out/'discovery'/'staged_result.json').read_text())
            self.assertEqual(doc['model_checker']['before']['status'],'ANALYTICAL_ONLY_NOT_RMC')
            self.assertEqual(doc['model_checker']['after']['status'],'ANALYTICAL_ONLY_NOT_RMC')

    def test_moving_obstacle_is_a_known_occupancy_schedule(self):
        case,k,w=load_configuration(ROOT/'examples'/'moving_timed_obstacle.json')
        self.assertEqual(len(case.hazards),4)
        position_at_tick={}
        for h in case.hazards:
            for t in range(h.start,h.end+1):
                self.assertNotIn(t,position_at_tick)
                position_at_tick[t]=(h.x,h.y)
        self.assertEqual(position_at_tick[2],(2,1))
        self.assertEqual(position_at_tick[3],(2,2))
        self.assertEqual(position_at_tick[5],(2,3))
        data=prepare(ROOT/'examples'/'moving_timed_obstacle.json',1,0)
        self.assertTrue(data['baseline']['collision'])
        self.assertEqual(data['selected']['name'],'auto_02_wait0')
        self.assertFalse(data['selected']['collision'])

    def test_discovery_has_fixed_first_waypoint_and_no_advance_during_check(self):
        data=prepare(ROOT/'examples'/'newly_discovered_obstacle.json',1,0)
        frames=_staged_frames(data)
        self.assertEqual(frames[0]['position'],[0,2])
        self.assertEqual(frames[1]['position'],[1,2])
        self.assertEqual([x['tick'] for x in frames[:4]],[0,1,1,1])
        self.assertEqual(frames[0]['model'],'initial (empty)')
        self.assertEqual(frames[1]['model'],'initial (empty)')
        self.assertEqual(frames[2]['model'],'updated')
        self.assertEqual(frames[3]['model'],'updated')
        self.assertEqual(frames[-1]['position'],[4,2])
        self.assertEqual(frames[-1]['phase'],'GOAL')
        self.assertNotIn('[2,4]',frames[0]['svg'])

    def test_committed_rebeca_examples_match_frozen_generator(self):
        from rebeca_planner import grid, rmc
        case,k,w=load_configuration(ROOT/'examples'/'temporary_hazard.json')
        _,pool=grid.make_candidates(case.n,k,w)
        folder=ROOT/'examples'/'generated_rebeca'
        for fname,plan_id in [('unsafe_direct.rebeca','direct_wait0'),
                              ('safe_detour.rebeca','auto_02_wait0')]:
            plan=next(p for p in pool if p.id==plan_id)
            self.assertEqual((folder/fname).read_text(),m.generate_model(plan,case))
        self.assertEqual((folder/'collision.property').read_text(),rmc.PROPERTY)

    def test_missing_rmc_jar_fails_before_emitting_model_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                run_showcases(ROOT/'examples',Path(d)/'output',Path(d)/'missing.jar')
            self.assertFalse((Path(d)/'output').exists())

    def test_rmc_mode_calls_actual_solve_with_oracle_consistency_check(self):
        # Mock only the external RMC orchestration. This tests that the --rmc
        # branch requests a real verifier; it does NOT replace the RMC test.
        with tempfile.TemporaryDirectory() as d:
            jar=Path(d)/'rmc.jar';jar.touch()
            calls=[]
            def fake_solve(config,folder,jar_arg,timeout,oracle_only=False):
                self.assertFalse(oracle_only)
                self.assertEqual(jar_arg,jar)
                data=prepare(config,1,0)
                s=data['selected']
                assert s
                calls.append(config.name)
                manifest={'status':'RMC_VERIFIED_PLAN'}
                doc={'selected':{'route':s['route'],'wait':s['wait']},
                     'replanning':{'rmc_calls':3}}
                return manifest,doc
            with patch('rebeca_planner.showcases.solve',side_effect=fake_solve):
                result=run_showcases(ROOT/'examples',Path(d)/'results',jar)
            self.assertEqual(len(calls),4)  # two known cases, before, after
            self.assertEqual(result['mode'],'RMC_AND_ANALYTICAL_REPLAYS')
            self.assertEqual(result['scenarios'][-1]['verification']['before']['status'],'RMC_VERIFIED_PLAN')
            self.assertEqual(result['scenarios'][-1]['verification']['after']['status'],'RMC_VERIFIED_PLAN')

    def test_rmc_mismatch_fails_closed(self):
        from rebeca_planner.showcases import _assert_match
        data=prepare(ROOT/'examples'/'temporary_hazard.json',1,0)
        with self.assertRaises(AssertionError):
            _assert_match(data,{'selected':{'route':'direct','wait':0}})

if __name__=='__main__':unittest.main()
