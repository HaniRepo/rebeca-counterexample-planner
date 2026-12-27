"""Run these offline (no MuJoCo binary or RMC JAR required).

These are software-only tests and do not certify new RMC or physics results.
"""
from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from timing import discrete_arrival_times, ExecutionSchedule, hazard_active
from physics import xml_model,controller,angle_delta
from bridge import require_real_evidence


class TimingTests(unittest.TestCase):
    def test_temporary_wait_times(self):
        self.assertEqual(discrete_arrival_times((0,2,0),0,0),(0,1,2,5,6))
        self.assertEqual(discrete_arrival_times((0,2,0),2,1),(0,1,5,8,9))

    def test_strict_gain_times(self):
        self.assertEqual(discrete_arrival_times((0,4,0),0,0),(0,1,2,7,8))

    def test_residence_hold(self):
        schedule=ExecutionSchedule((0,1,2,5,6))
        self.assertEqual(schedule.active_destination(2.5),2)
        self.assertEqual(schedule.action(2.5),'WAIT')
        self.assertEqual(schedule.active_destination(4.5),3)
        self.assertEqual(schedule.action(4.5),'MOVE')

    def test_active_window_boundary(self):
        self.assertTrue(hazard_active(2,4,2.,1.))
        self.assertTrue(hazard_active(2,4,4.,1.))
        self.assertFalse(hazard_active(2,4,4.2,1.))

    def test_delay_invalid(self):
        with self.assertRaises(ValueError):
            discrete_arrival_times((0,1,0),3,0)
        with self.assertRaises(ValueError):
            discrete_arrival_times((0,-1),0,0)


class MuJoCoStaticInterfaceTests(unittest.TestCase):
    def test_model_structure(self):
        model=ET.fromstring(xml_model([{'x':3,'y':2,'start':2,'end':4}]))
        self.assertEqual(model.tag,'mujoco')
        self.assertEqual(len(model.findall('./worldbody/body[@name="robot"]/joint')),3)
        self.assertEqual(len(model.findall('./actuator/velocity')),3)
        self.assertIsNotNone(model.find('./worldbody/body[@name="hazard_0"]'))
        self.assertEqual(len(model.findall('./worldbody/body[@name="robot"]/geom')),7)
        self.assertIsNotNone(model.find('./worldbody/camera[@name="top_down"]'))
        self.assertIsNotNone(model.find('./worldbody/body[@name="robot"]/geom[@name="wheel_1_1"]'))

    def test_model_has_separate_mocap_hazards(self):
        m=ET.fromstring(xml_model([{'x':2,'y':1},{'x':3,'y':3}]))
        self.assertEqual([x.get('mocap') for x in m.findall('./worldbody/body')][1:],['true','true'])

    def test_simple_feedback_commands(self):
        vx,vy,w=controller(0,0,0,(1,0),0)
        self.assertGreater(vx,0)
        self.assertEqual(vy,0)
        self.assertEqual(w,0)
        self.assertLessEqual(vx,0.9)

    def test_yaw_wraparound(self):
        import math
        self.assertAlmostEqual(angle_delta(math.pi-0.1,-math.pi+0.1),-.2,places=6)


class EvidenceTests(unittest.TestCase):
    def test_oracle_cannot_be_renamed_verified(self):
        e={'status':'ORACLE_ONLY_NOT_RMC'}
        r={'status':'SAFE_PLAN_SELECTED','mode':'ORACLE_ONLY_NOT_RMC','selected':{'id':'p'}}
        require_real_evidence(e,r,True)
        with self.assertRaises(RuntimeError): require_real_evidence(e,r,False)

    def test_no_rmc_without_xml(self):
        e={'status':'RMC_VERIFIED_PLAN'}
        r={'status':'SAFE_PLAN_SELECTED','mode':'RMC','selected':{'id':'p'},
           'events':[{'decision':'CHECKED','rmc_result':'satisfied',
                      'candidate':'p','report':'/no/such/path/out.xml'}]}
        with self.assertRaises(RuntimeError): require_real_evidence(e,r,False)

    def test_no_safe_plan_fails_closed(self):
        with self.assertRaises(RuntimeError):
            require_real_evidence({'status':'RMC_VERIFIED_PLAN'},{'status':'INCONCLUSIVE'},False)

    def test_scenario_configs(self):
        for path in (ROOT/'scenarios').glob('*.json'):
            data=json.loads(path.read_text())
            self.assertGreaterEqual(data['grid_size'],5)
            self.assertGreater(len(data['hazards']),0)


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: import rebeca_planner.multiwait_cli
        except ImportError: raise unittest.SkipTest('Existing planning package not installed; use activated project venv')

    def invoke(self,scenario,output):
        return subprocess.run([sys.executable,str(ROOT/'run_demo.py'),
                  '--scenario',scenario,'--oracle-only','--plan-only','--out',str(output)],
                  capture_output=True,text=True,cwd=ROOT,timeout=30)

    def test_temporary_selection(self):
        with tempfile.TemporaryDirectory() as d:
            o=Path(d)/'exp'
            p=self.invoke('temporary',o)
            self.assertEqual(p.returncode,0,p.stderr)
            data=json.loads((o/'experiment_manifest.json').read_text())
            self.assertEqual(data['selected_waits'],[0,2,0])
            self.assertFalse(data['formal_model_verified'])
            self.assertTrue((o/'rebeca_evidence'/'selected_multiwait.rebeca').is_file())

    def test_persistent_route_change(self):
        with tempfile.TemporaryDirectory() as d:
            o=Path(d)/'exp'
            p=self.invoke('persistent',o)
            self.assertEqual(p.returncode,0,p.stderr)
            data=json.loads((o/'experiment_manifest.json').read_text())
            self.assertEqual(len(data['selected_path'])-1,6)
            self.assertEqual(data['selected_waits'],[0,0,0,0,0])

    def test_strict_gain_late_wait_in_source(self):
        with tempfile.TemporaryDirectory() as d:
            o=Path(d)/'exp'
            p=self.invoke('strict_gain',o)
            self.assertEqual(p.returncode,0,p.stderr)
            data=json.loads((o/'experiment_manifest.json').read_text())
            self.assertEqual(data['selected_waits'],[0,4,0])
            self.assertIn('self.move(3) after(5)',(o/'rebeca_evidence'/'selected_multiwait.rebeca').read_text())

    def test_discovery_source_diff(self):
        with tempfile.TemporaryDirectory() as d:
            o=Path(d)/'exp'
            p=self.invoke('discovery',o)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertIn('predeparture', (o/'observation_record.json').read_text().lower())
            self.assertIn('checkPosition',(o/'predeparture_observation_model.diff').read_text())

    def test_missing_jar_never_verifies(self):
        with tempfile.TemporaryDirectory() as d:
            o=Path(d)/'exp'
            p=subprocess.run([sys.executable,str(ROOT/'run_demo.py'),
               '--scenario','temporary','--rmc',str(Path(d)/'missing.jar'),
               '--plan-only','--out',str(o)],capture_output=True,text=True,cwd=ROOT,timeout=10)
            self.assertNotEqual(p.returncode,0)
            stat=json.loads((o/'run_status.json').read_text())
            self.assertEqual(stat['status'],'HALTED_ON_ERROR')
            self.assertFalse(stat['formal_model_verified'])

if __name__=='__main__': unittest.main()
