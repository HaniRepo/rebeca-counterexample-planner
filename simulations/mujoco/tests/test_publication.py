"""Offline publication checks; they never claim to run real RMC or MuJoCo."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from publish_media import publish, validate_experiment
from update_main_readme import insert


def as_json(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj),encoding='utf-8')


def stage_sample(root:Path, name:str, *, rmc=True, physics=True):
    case=root/name
    evidence=(case/'phase1_after_observation'/'rebeca_evidence'
              if name=='discovery' else case/'rebeca_evidence')
    selected=b'reactiveclass Robot {}\n'
    sha=hashlib.sha256(selected).hexdigest()
    model=evidence/'selected_multiwait.rebeca'
    model.parent.mkdir(parents=True,exist_ok=True)
    model.write_bytes(selected)
    id='plan_sample'
    checked=evidence/'checked_models'/id
    checked.mkdir(parents=True,exist_ok=True)
    (checked/'candidate.rebeca').write_bytes(selected)
    (checked/'out.xml').write_text('<report>RMC satisfied</report>')
    as_json(evidence/'result.json',{
      'mode':'RMC' if rmc else 'ORACLE_ONLY_NOT_RMC','status':'SAFE_PLAN_SELECTED',
      'selected':{'id':id},'events':[{'decision':'CHECKED','rmc_result':'satisfied',
                                    'candidate':id,'report':str(checked/'out.xml')}],
    })
    as_json(case/'experiment_manifest.json',{
        'simulation_engine':'MuJoCo','formal_checker_mode':'RMC' if rmc else 'ORACLE_ONLY_NOT_RMC',
        'formal_model_verified':rmc,'source_sha256':sha,
        'physics':{'engine':'mujoco','physics_experiment_pass':physics,
                    'any_approximate_footprint_overlap':False,
                    'max_waypoint_error_at_nominal_ticks_m':0.01},
        'selected_path':[[0,2],[1,2]],'selected_waits':[],
        'rmc_checks':1,'certified_pruned_candidates':0,
    })
    as_json(case/'run_status.json',{
        'status':'PHYSICS_FINISHED','formal_model_verified':rmc,
        'physics_experiment_pass':physics})
    phys=case/'physics';phys.mkdir()
    (phys/'mujoco_motion.mp4').write_bytes(b'\x00\x00\x00\x18ftypisom\x00\x00\x02\x00')
    (phys/'mujoco_motion.gif').write_bytes(b'GIF89a')
    (phys/'mujoco_motion.png').write_bytes(b'\x89PNG\r\n\x1a\n')


class PublicationTests(unittest.TestCase):
    def test_require_all_three_and_keep_git_media_separate(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); repo=root/'repo'; simulator=repo/'simulations'/'mujoco'
            simulator.mkdir(parents=True)
            (simulator/'run_demo.py').write_text('# test fixture\n')
            results=root/'results';results.mkdir()
            for name in ('temporary','persistent','discovery'):
                stage_sample(results,name)
            dest=publish(results,repo)
            self.assertTrue((dest/'discovery.xml').exists())
            self.assertTrue((dest/'persistent.mp4').exists())
            self.assertEqual(len(list(dest.glob('*.json'))),3)
            with self.assertRaises(FileExistsError):publish(results,repo)
            self.assertEqual(dest,publish(results,repo,replace=True))

    def test_oracle_and_failed_physics_never_publish(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            stage_sample(root,'temporary',rmc=False)
            with self.assertRaisesRegex(ValueError,'real RMC'):
                validate_experiment(root/'temporary','temporary')
            stage_sample(root,'persistent',physics=False)
            with self.assertRaisesRegex(ValueError,'physics'):
                validate_experiment(root/'persistent','persistent')

    def test_tampered_model_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            stage_sample(root,'temporary')
            (root/'temporary'/'rebeca_evidence'/'selected_multiwait.rebeca').write_text('tamper')
            with self.assertRaisesRegex(ValueError,'SHA256'):
                validate_experiment(root/'temporary','temporary')

    def test_readme_insert_preserves_existing_content_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d); media=repo/'simulations'/'mujoco'/'media'
            media.mkdir(parents=True)
            for n in ('temporary','persistent','discovery'):
                for ext in ('mp4','gif'): (media/f'{n}.{ext}').write_bytes(b'x')
            readme=repo/'README.md'
            readme.write_text('# Project\n\n### Windows\n\nKeep this.\n\n## Three demonstration scenarios\n\nExisting content.\n')
            self.assertTrue(insert(readme,repo))
            first=readme.read_text()
            self.assertIn('### Windows',first)
            self.assertIn('Existing content.',first)
            self.assertIn('simulations/mujoco/media/temporary.mp4',first)
            self.assertFalse(insert(readme,repo))
            self.assertEqual(first,readme.read_text())

    def test_readme_refuses_broken_links(self):
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d);readme=repo/'README.md';readme.write_text('# Hello\n')
            with self.assertRaises(FileNotFoundError):insert(readme,repo)
            self.assertEqual(readme.read_text(),'# Hello\n')

if __name__=='__main__':unittest.main()
