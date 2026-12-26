"""Multi-wait proofs tested against a finite independent timing/oracle enumeration."""
from __future__ import annotations

import itertools
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from rebeca_planner import grid, model as old, multiwait as mw
from rebeca_planner.multiwait_cli import run


class MultiWaitTests(unittest.TestCase):
    def setUp(self):
        self.path=tuple((x,2) for x in range(5))
        self.case=mw.Case('strict',5,(mw.Hazard(1,2,5,6),mw.Hazard(3,2,4,6)))

    def plan(self,waits):
        return mw.MultiWaitCandidate('direct',tuple(waits),self.path)

    def test_prefix_sum_time_all_six_delays(self):
        for waits in itertools.product(range(3),repeat=3):
            plan=self.plan(waits)
            for ds in mw.DS:
                for da in mw.DA:
                    ts=[mw.time_at_step(plan,j,ds,da) for j in range(5)]
                    self.assertEqual(ts,[0,1,2+waits[0]+ds+da,
                                         3+waits[0]+waits[1]+ds+da,
                                         4+sum(waits)+ds+da])
                    self.assertEqual(ts,sorted(ts))

    def test_scalar_embedding_same_times_and_safety(self):
        for w in range(5):
            multi=self.plan((w,0,0))
            scalar=old.Candidate('direct',w,self.path)
            for ds in mw.DS:
                for da in mw.DA:
                    for j in range(5):
                        self.assertEqual(mw.time_at_step(multi,j,ds,da),
                                         0 if j==0 else old.time_at_step(scalar,j,ds,da))
            for hazards in ((),(mw.Hazard(2,2,2,4),),self.case.hazards):
                case=mw.Case('test',5,hazards)
                self.assertEqual(mw.analytical_unsafe(multi,case),old.analytical_unsafe(scalar,case))

    def test_independent_tick_by_tick_collision_oracle(self):
        # Ground truth computes the occupied cell at every integer tick,
        # independently of the arrival/residence-guard implementation.
        for x in range(5):
            for a,b in ((0,0),(2,3),(4,6),(7,8)):
                case=mw.Case('tick',5,(mw.Hazard(x,2,a,b),))
                for waits in itertools.product(range(3),repeat=3):
                    plan=self.plan(waits)
                    brute_bad=False
                    for ds in mw.DS:
                        for da in mw.DA:
                            ts=[mw.time_at_step(plan,j,ds,da) for j in range(5)]
                            for t in range(ts[-1]+1):
                                idx=max(j for j in range(5) if ts[j]<=t)
                                if plan.path[idx]==(x,2) and a<=t<=b:
                                    brute_bad=True
                    self.assertEqual(mw.analytical_unsafe(plan,case),brute_bad,
                                     (x,a,b,waits))

    def test_strict_gain_as_proved(self):
        self.assertFalse(mw.analytical_unsafe(self.plan((0,4,0)),self.case))
        for w in range(5):
            self.assertTrue(mw.analytical_unsafe(self.plan((w,0,0)),self.case))

    def test_generator_schedules_each_wait(self):
        source=mw.generate_model(self.plan((0,4,2)),self.case)
        self.assertIn('if (step == 2) { self.move(3) after(5); }',source)
        self.assertIn('if (step == 3) { self.move(4) after(3); }',source)
        self.assertIn('robot.proceed() after(chosenDa + 0)',source)
        self.assertIn('prevTime <= 6 && actualMoveTime > 5',source)
        self.assertIn('prevTime <= 6 && actualMoveTime > 4',source)
        self.assertEqual(source.count('reactiveclass'),4)

    def test_first_move_guard_unaffected(self):
        source=mw.generate_model(self.plan((0,0,0)),self.case)
        self.assertIn('self.move(1) after(1);',source)
        self.assertIn('self.terminalLoop();',source)

    def test_arrival_cut_is_route_scoped_and_prefix_only(self):
        p=self.plan((0,0,0))
        witness=mw.oracle_verifier(p,self.case)['witness']
        self.assertEqual(witness['kind'],'arrival')
        cut=mw.learn_cut(p,self.case,witness,4)
        self.assertEqual(cut.step,3)
        self.assertEqual(cut.kind,'arrival_prefix')
        self.assertTrue(cut.covers(self.plan((0,0,4))))
        self.assertFalse(cut.covers(self.plan((0,4,0))))
        self.assertFalse(cut.covers(mw.MultiWaitCandidate('another',(0,0,0),self.path)))

    def test_all_certified_arrival_cuts_preserve_safe_vectors(self):
        # Several hazard cells/windows, exhaustive over every 3^3 wait vector.
        for hz in [mw.Hazard(x,2,a,b) for x in range(1,5)
                   for a in range(0,8) for b in range(a,min(a+3,9))]:
            case=mw.Case('bounded',5,(hz,))
            plans=[self.plan(ws) for ws in itertools.product(range(3),repeat=3)]
            for p in plans:
                for w in mw.collision_witnesses(p,case):
                    step,x,y,t,ds,da,h=w
                    certificate={'kind':'arrival','failure_step':step,
                                 'failure_move_time':t,'chosen_ds':ds,'chosen_da':da,
                                 'failure_position':[x,y],'hazard':h.as_dict()}
                    cut=mw.learn_cut(p,case,certificate,2)
                    for q in plans:
                        if cut.covers(q):
                            self.assertTrue(mw.analytical_unsafe(q,case),(case,p,q))

    def test_residence_cut_is_only_full_vector(self):
        case=mw.Case('r',5,(mw.Hazard(2,2,3,5),))
        p=self.plan((0,3,0))
        w=next(mw.residence_witnesses(p,case))
        step,x,y,tick,ds,da,h=w
        witness={'kind':'residence','failure_step':step,'failure_position':[x,y],
                 'failure_move_time':mw.time_at_step(p,step,ds,da),
                 'residence_start':mw.time_at_step(p,step-1,ds,da),
                 'collision_tick':tick,'chosen_ds':ds,'chosen_da':da,'hazard':h.as_dict()}
        cut=mw.learn_cut(p,case,witness,4)
        self.assertTrue(cut.covers(p))
        self.assertFalse(cut.covers(self.plan((0,4,0))))
        self.assertEqual(cut.kind,'exact')

    def test_bad_certificate_fails_closed(self):
        p=self.plan((0,0,0)); witness=mw.oracle_verifier(p,self.case)['witness']
        for changes in ({'failure_move_time':900},{'failure_position':[4,4]},
                        {'chosen_da':11},{'failure_step':999}):
            bad={**witness,**changes}
            with self.assertRaises(mw.MultiWaitError):
                mw.learn_cut(p,self.case,bad,4)

    def test_cost_order_exact_and_complete_for_small_domain(self):
        paths=[self.path,((0,2),(1,2),(1,1),(2,1),(2,2),(3,2),(4,2))]
        got=list(mw.ordered_candidates(paths,2))
        self.assertEqual(len(got),3**3+3**5)
        self.assertEqual(len(set((p.route,p.waits) for p in got)),len(got))
        got_keys=[(p.worst_case_goal_tick,0 if p.route=='direct' else 1,p.waits) for p in got]
        self.assertEqual(got_keys,sorted(got_keys))

    def test_guided_matches_bruteforce_min_cost(self):
        paths=[self.path]
        result=mw.solve_guided(self.case,paths,4,lambda p:mw.oracle_verifier(p,self.case))
        self.assertEqual(result['status'],'SAFE_PLAN_SELECTED')
        self.assertEqual(result['selected']['waits'],[0,4,0])
        feasible=[p for p in mw.ordered_candidates(paths,4) if not mw.analytical_unsafe(p,self.case)]
        self.assertEqual(result['selected']['worst_case_goal_tick'],min(x.worst_case_goal_tick for x in feasible))
        naive=mw.solve_guided(self.case,paths,4,lambda p:mw.oracle_verifier(p,self.case),strategy='naive')
        self.assertEqual(naive['selected']['worst_case_goal_tick'],result['selected']['worst_case_goal_tick'])
        self.assertLess(result['checks'],naive['checks'])

    def test_limit_is_inconclusive_not_no_safe(self):
        result=mw.solve_guided(self.case,[self.path],4,lambda p:mw.oracle_verifier(p,self.case),candidate_limit=1)
        self.assertEqual(result['status'],'INCONCLUSIVE_CANDIDATE_LIMIT')

    def test_inconclusive_verifier_refused(self):
        with self.assertRaises(mw.MultiWaitError):
            mw.solve_guided(self.case,[self.path],4,lambda p:{'rmc_result':'timeout'})

    def test_first_move_obstacle_cut_covers_all_waits(self):
        case=mw.Case('first',5,(mw.Hazard(1,2,1,1),))
        p=self.plan((0,0,0))
        witness=mw.oracle_verifier(p,case)['witness']
        self.assertEqual(witness['failure_step'],1)
        cut=mw.learn_cut(p,case,witness,4)
        self.assertTrue(all(cut.covers(q) for q in mw.ordered_candidates([self.path],4)))

    def test_cli_writes_models_and_analytical_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            infile=folder/'input.json'
            infile.write_text(json.dumps({'grid_size':5,'max_routes':1,'max_wait':4,
                                          'hazards':[h.as_dict() for h in self.case.hazards]}))
            result=run(infile,folder/'out',None,30,True,10000)
            self.assertEqual(result['selected']['waits'],[0,4,0])
            self.assertEqual(result['scalar_baseline_analytical_only']['status'],
                             'NO_SAFE_PLAN_IN_SINGLE_WAIT_DOMAIN')
            self.assertTrue((folder/'out'/'selected_multiwait.rebeca').is_file())
            self.assertTrue((folder/'out'/'selected_route.svg').is_file())
            self.assertEqual(json.loads((folder/'out'/'manifest.json').read_text())['status'],'ORACLE_ONLY_NOT_RMC')

    def test_cli_missing_rmc_jar_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            infile=folder/'input.json';infile.write_text(json.dumps({'grid_size':5,'max_routes':1,
                                                                     'max_wait':4,'hazards':[]}))
            with self.assertRaises(FileNotFoundError):
                run(infile,folder/'out',None,30,False,1000)
            self.assertEqual(json.loads((folder/'out'/'manifest.json').read_text())['status'],'HALTED_UNVERIFIED')

    def test_parse_archived_single_wait_xml_compatible(self):
        root=Path(__file__).resolve().parents[1]
        folder=root/'examples/formal_evidence/archived_rmc/after_direct'
        if not (folder/'out.xml').is_file():
            self.skipTest('Archived prior RMC evidence not installed')
        case=mw.Case('temporary',5,(mw.Hazard(2,2,2,4),))
        p=self.plan((0,0,0))
        verdict=mw.parse_report(folder/'out.xml',p,case)
        self.assertEqual(verdict['rmc_result'],'assertion failed')
        self.assertEqual(verdict['witness']['kind'],'arrival')
        self.assertEqual(mw.learn_cut(p,case,verdict['witness'],4).step,2)

    def test_goal_residence_model(self):
        case=mw.Case('goal',5,(mw.Hazard(4,2,4,4),))
        p=self.plan((0,0,0))
        self.assertTrue(mw.analytical_unsafe(p,case))
        self.assertFalse(mw.analytical_unsafe(self.plan((0,4,0)),case))

    def test_intermediate_long_wait_can_cause_collision(self):
        case=mw.Case('long',5,(mw.Hazard(2,2,5,5),))
        self.assertTrue(mw.analytical_unsafe(self.plan((0,4,0)),case))
        self.assertTrue(any(x[0]==3 for x in mw.residence_witnesses(self.plan((0,4,0)),case)))


if __name__=='__main__':
    unittest.main()
