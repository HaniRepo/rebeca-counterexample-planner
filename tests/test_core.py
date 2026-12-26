import unittest
import hashlib
import json
import tempfile
from pathlib import Path
from rebeca_planner import (Hazard, Case, Candidate, generate_model, analytical_unsafe,
    make_candidates, time_at_step, learned_cut, run_strategy, oracle_verifier)
from rebeca_planner.cli import load_configuration, solve

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.path=tuple((x,2) for x in range(5))
        self.plan=Candidate('direct',0,self.path)

    def test_timing(self):
        self.assertEqual(time_at_step(self.plan,1,2,1),1)
        self.assertEqual(time_at_step(self.plan,2,2,1),5)

    def test_model_contains_waiting_monitor(self):
        text=generate_model(self.plan,Case('one',5,(Hazard(1,2,2,4),)))
        self.assertIn('prevX == 1 && prevY == 2',text)
        self.assertIn('prevTime <= 4 && actualMoveTime > 2',text)
        self.assertIn('collisionFree', __import__('rebeca_planner.rmc', fromlist=['PROPERTY']).PROPERTY)

    def test_residence_collision(self):
        self.assertTrue(analytical_unsafe(self.plan,Case('one',5,(Hazard(1,2,2,4),))))

    def test_free_world(self):
        self.assertFalse(analytical_unsafe(self.plan,Case('clear',5,())))

    def test_multiple_hazards(self):
        self.assertTrue(analytical_unsafe(self.plan,Case('multi',5,(Hazard(1,1,1,5),Hazard(2,2,2,4)))))

    def test_arrival_cut_is_route_scoped(self):
        case=Case('one',5,(Hazard(2,2,2,4),))
        witness=oracle_verifier(self.plan,case)['witness']
        self.assertEqual(learned_cut(self.plan,case,witness,4),(0,2))

    def test_residence_cut_is_exact_wait(self):
        case=Case('residence',5,(Hazard(1,2,2,4),))
        witness=oracle_verifier(self.plan,case)['witness']
        # Oracle may choose residence: collision at (1,2) occurs during [1,2+ds+da).
        self.assertEqual(witness['kind'],'residence')
        self.assertEqual(learned_cut(self.plan,case,witness,4),(0,0))

    def test_enumerated_pool(self):
        paths,pool=make_candidates(5,12,4)
        self.assertEqual(len(pool),60)
        self.assertEqual(paths[0],self.path)

    def test_guided_matches_oracle_min_cost(self):
        case=Case('obstacle',5,(Hazard(2,2,2,80),))
        _,pool=make_candidates(5,12,4)
        res=run_strategy('guided',pool,case,lambda c:oracle_verifier(c,case),4)
        feasible=[p for p in pool if not analytical_unsafe(p,case)]
        self.assertIsNotNone(res['selected'])
        self.assertEqual(res['selected']['worst_case_goal_tick'],min(x.worst_case_goal_tick for x in feasible))

    def test_cli_fails_closed_without_rmc(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'input.json';p.write_text(json.dumps({'grid_size':5,'hazards':[]}))
            with self.assertRaises(FileNotFoundError):solve(p,Path(d)/'out',None,30,False)
            status=json.loads((Path(d)/'out'/'manifest.json').read_text())
            self.assertEqual(status['status'],'HALTED_UNVERIFIED')

    def test_cli_oracle_labels_result(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'input.json';p.write_text(json.dumps({'grid_size':5,'hazards':[]}))
            status,result=solve(p,Path(d)/'out',None,30,True)
            self.assertEqual(status['status'],'ORACLE_ONLY_NOT_RMC')
            self.assertIsNotNone(result['selected'])

if __name__=='__main__':unittest.main()
