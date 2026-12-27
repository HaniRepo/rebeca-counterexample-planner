from pathlib import Path
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from show_three_scenarios import make_gallery
from physics import xml_model

class GalleryTests(unittest.TestCase):
    def test_gallery_all_scenarios_and_sources(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            records=[]
            for name in ('temporary','persistent','discovery'):
                phys=out/name/'physics'
                phys.mkdir(parents=True)
                (phys/'mujoco_motion.gif').write_bytes(b'GIF89a')
                result={
                  'formal_checker_mode':'RMC','formal_model_verified':True,
                  'selected_path':[[0,2],[1,2],[2,2]],'selected_waits':[0],
                  'rmc_checks':2,'certified_pruned_candidates':1,
                  'physics':{'physics_experiment_pass':True,'max_waypoint_error_at_nominal_ticks_m':.012},
                }
                records.append({'scenario':name,'result':result})
            html=make_gallery(out,records).read_text()
            self.assertEqual(html.count('class="card"'),3)
            self.assertIn('Open animated GIF',html)
            self.assertIn('RMC-VERIFIED DISCRETE PLAN',html)
            self.assertIn('Predeparture discovery',html)
    def test_oracle_result_not_labeled_verified(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            result={'formal_checker_mode':'ORACLE_ONLY_NOT_RMC','formal_model_verified':False,
                'selected_path':[[0,2],[1,2]],'selected_waits':[],
                'physics':{'physics_experiment_pass':True}}
            txt=make_gallery(p,[{'scenario':'temporary','result':result}]).read_text()
            self.assertIn('ANALYTICAL ONLY',txt)
            self.assertNotIn('class="tag">RMC-VERIFIED',txt)
    def test_visual_model_decorative_wheels(self):
        model=ET.fromstring(xml_model([],initial_cell=(0,2)))
        car=model.find('./worldbody/body[@name="robot"]')
        wheels=[g for g in car.findall('geom') if g.get('name','').startswith('wheel_')]
        self.assertEqual(len(wheels),4)
        self.assertTrue(all(g.get('contype')=='0' and g.get('mass')=='0' for g in wheels))

if __name__=='__main__': unittest.main()
