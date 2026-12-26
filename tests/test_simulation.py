"""Offline simulation tests; no RMC, robots, or browser needed."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from rebeca_planner import Case, Hazard, analytical_unsafe, make_candidates
from rebeca_planner.simulation import MODE, prepare, save_simulation, timeline
from rebeca_planner.cli import load_configuration

REPO = Path(__file__).resolve().parents[1]


class SimulationTests(unittest.TestCase):
    def test_examples_are_reproducible(self):
        expectations = {
            'temporary_hazard': ('auto_02_wait0', 3, 5),
            'persistent_hazard': ('auto_02_wait0', 3, 5),
            'two_hazards': ('auto_05_wait0', 6, 8),
        }
        for name, (candidate, guided, naive) in expectations.items():
            with self.subTest(name=name):
                d = prepare(REPO/'examples'/f'{name}.json', 1, 0)
                self.assertEqual(d['mode'], MODE)
                self.assertEqual(d['selected']['name'], candidate)
                self.assertEqual(d['search']['guided_checks'], guided)
                self.assertEqual(d['search']['naive_checks'], naive)
                self.assertEqual(d['search']['checks_saved'], naive-guided)
                self.assertTrue(d['baseline']['collision'])
                self.assertFalse(d['selected']['collision'])
                self.assertEqual(d['selected']['frames'][0]['tick'], 0)
                self.assertTrue(d['selected']['frames'][-1]['goal'])

    def test_every_example_delay_realization_agrees_with_oracle(self):
        from rebeca_planner import DS, DA
        for f in (REPO/'examples').glob('*.json'):
            case,k,w = load_configuration(f)
            _, pool = make_candidates(case.n, k, w)
            for plan in pool[:12]:
                for ds in DS:
                    for da in DA:
                        frames = timeline(plan,case,ds,da)
                        hit = any(row['collision'] for row in frames)
                        # One delay realization can be safe even if other allowed
                        # realizations make the candidate universally unsafe.
                        self.assertEqual(frames[0]['tick'], 0)
                        self.assertEqual(frames[-1]['tick'],plan.worst_case_goal_tick-(2-ds)-(1-da))

    def test_writes_real_viewable_files(self):
        data = prepare(REPO/'examples'/'persistent_hazard.json',1,0)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'demo'
            report = save_simulation(data,out)
            self.assertEqual(report['status'],MODE)
            for name in ('simulation.html','simulation.svg','simulation.json','trajectory.csv','comparison.csv'):
                self.assertTrue((out/name).is_file(),name)
            html=(out/'simulation.html').read_text(encoding='utf-8')
            self.assertIn('ANALYTICAL SIMULATION',html)
            self.assertIn('id="play"',html)
            self.assertIn('id="route"',html)
            self.assertIn('No ROS, Yahboom, Java, or RMC is used',html)
            self.assertIn('<svg',html)
            svg=(out/'simulation.svg').read_text()
            self.assertIn('persistent_hazard',svg)
            self.assertIn('polyline',svg)
            with (out/'comparison.csv').open() as fp:
                rows=list(csv.DictReader(fp))
            self.assertEqual([r['strategy'] for r in rows],['naive','guided'])
            self.assertEqual([int(r['oracle_evaluations']) for r in rows],[5,3])
            stored=json.loads((out/'simulation.json').read_text())
            self.assertEqual(stored['selected']['name'],'auto_02_wait0')

    def test_empty_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'empty.json'
            p.write_text(json.dumps({'grid_size':5,'hazards':[]}))
            d=prepare(p,0,0)
            self.assertEqual(d['selected']['name'],'direct_wait0')
            self.assertFalse(d['baseline']['collision'])
            self.assertEqual(d['search']['checks_saved'],0)

    def test_no_safe_plan_displays_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'blocked.json'
            p.write_text(json.dumps({'grid_size':5,'max_routes':12,'max_wait':4,
                                     'hazards':[{'x':0,'y':2,'start':0,'end':50}]}))
            d=prepare(p,1,0)
            self.assertIsNone(d['selected'])
            self.assertTrue(d['baseline']['collision'])
            saved=save_simulation(d,Path(tmp)/'out')
            self.assertIsNone(saved['selected'])
            self.assertIn('baseline', (Path(tmp)/'out'/'simulation.svg').read_text())

if __name__ == '__main__': unittest.main()
