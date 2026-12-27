"""Mock driver validates exports/wiring ONLY, not actual MuJoCo dynamics."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from physics import run_mujoco

class Model:
    def __init__(self):
        self.opt=types.SimpleNamespace(timestep=0.01)
    @classmethod
    def from_xml_string(cls,xml):
        assert '<mujoco' in xml
        return cls()
    def body(self,name):
        return types.SimpleNamespace(mocapid=[int(name.split('_')[-1])])

class Data:
    def __init__(self,model):
        self.qpos=[0.,0.,0.]
        self.qvel=[0.,0.,0.]
        self.ctrl=[0.,0.,0.]
        self.mocap_pos={0:[0,0,-5]}
        self.mocap_quat={0:[1,0,0,0]}
        self.time=0.

def step(model,data):
    dt=model.opt.timestep
    for j in range(3):
        data.qvel[j]=data.qvel[j]*.8+data.ctrl[j]*.2
        data.qpos[j]+=data.qvel[j]*dt
    data.time+=dt

class MockPhysicsPipeline(unittest.TestCase):
    def test_trace_and_visual_video_from_mocked_dynamics(self):
        fake=types.SimpleNamespace(MjModel=Model,MjData=Data,mj_forward=lambda m,d:None,
                                   mj_step=step,__version__='MOCK_NOT_MUJOCO')
        import physics
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            with patch.dict(sys.modules,{'mujoco':fake}):
                report,trace=run_mujoco(
                    ((0,2),(1,2),(2,2),(3,2),(4,2)),
                    (0,2,0),
                    {'name':'mocked_temporary','grid_size':5,'hazards':
                       [{'x':3,'y':2,'start':2,'end':4}]},
                    out)
            self.assertTrue(report['physics_experiment_pass'],report)
            self.assertEqual(report['nominal_arrival_ticks'],[0,1,2,5,6])
            self.assertTrue(any(x['status']=='WAIT' for x in trace))
            self.assertTrue((out/'physics_trajectory.csv').is_file())
            self.assertTrue((out/'planar_proxy.xml').is_file())
            from visualize import render
            outputs=render(trace,((0,2),(1,2),(2,2),(3,2),(4,2)),(0,2,0),
                {'name':'MOCKED','grid_size':5,'hazards':[{'x':3,'y':2,'start':2,'end':4}]},
                'ORACLE_ONLY_NOT_RMC',out,fps=3)
            self.assertTrue(Path(outputs['gif']).is_file())
            self.assertTrue(Path(outputs['png']).is_file())
            if outputs['mp4']:
                self.assertTrue(Path(outputs['mp4']).is_file())

if __name__=='__main__':unittest.main()
