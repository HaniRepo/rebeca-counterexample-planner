"""Tests for the native desktop staged Rebeca showcase (headless)."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rebeca_planner import staged_desktop as demo


class StagedViewerTests(unittest.TestCase):
    def test_exact_three_scenarios_and_relevant_stages(self):
        stories = demo.storyboards()
        self.assertEqual([x.key for x in stories], ['timed','moving','discovery'])
        self.assertEqual([len(x.stages) for x in stories],[4,6,4])
        self.assertEqual(stories[0].stages[2].candidate.wait,3)
        self.assertEqual(len(stories[1].stages[4].case.hazards),4)
        self.assertEqual(len(stories[2].stages[0].case.hazards),0)
        self.assertEqual(len(stories[2].stages[1].case.hazards),1)

    def test_export_contains_actual_generated_rebeca_diff_svg_and_stats(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'outputs';result=demo.export_all(out)
            self.assertEqual(result['stages'],14)
            for story in demo.storyboards():
                for st in story.stages:
                    directory=out/story.key/st.key
                    self.assertEqual((directory/'candidate.rebeca').read_text(), demo.m.generate_model(st.candidate,st.case))
                    for filename in ('changes_from_previous.diff','map.svg','stage.json','collision.property'):
                        self.assertTrue((directory/filename).is_file())
            diff=(out/'timed/01_obstacle_direct/changes_from_previous.diff').read_text()
            self.assertIn('actualMoveTime >= 2',diff)
            wait=(out/'timed/02_obstacle_wait3/changes_from_previous.diff').read_text()
            self.assertIn('chosenDa + 3',wait)
            self.assertIn('14',str(len(json.loads((out/'summary.json').read_text())['rows'])))

    def test_archived_evidence_only_attached_to_exact_same_model_and_xml(self):
        stories=demo.storyboards()
        initial=stories[2].stages[0]
        record=demo._archived_record(initial,demo._model(initial))
        self.assertEqual((record['states'],record['transitions']), (79,91))
        self.assertEqual(record['source'],'ARCHIVED_RMC_2026_12_26')
        modified=demo._model(initial).replace('reactiveclass Robot','reactiveclass ROBOT')
        self.assertIsNone(demo._archived_record(initial,modified))
        moving=stories[1].stages[3]
        self.assertIsNone(demo._archived_record(moving,demo._model(moving)))

    def test_analytical_safety_wait_and_moving_and_witness_animation(self):
        timed,moving,discovery=demo.storyboards()
        self.assertFalse(demo.m.analytical_unsafe(timed.stages[0].candidate,timed.stages[0].case))
        self.assertTrue(demo.m.analytical_unsafe(timed.stages[1].candidate,timed.stages[1].case))
        self.assertFalse(demo.m.analytical_unsafe(timed.stages[2].candidate,timed.stages[2].case))
        self.assertTrue(demo.m.analytical_unsafe(moving.stages[3].candidate,moving.stages[3].case))
        self.assertFalse(demo.m.analytical_unsafe(moving.stages[-1].candidate,moving.stages[-1].case))
        self.assertEqual(demo.displayed_delay(timed.stages[1]),(0,0))
        ds,da=demo.displayed_delay(moving.stages[3])
        self.assertEqual(demo.position_at_tick(moving.stages[3].candidate,3,ds,da),(2,2))

    def test_fresh_rmc_verification_uses_xml_not_oracle_as_fake_statistics(self):
        story=demo.storyboards()[2]
        stage=story.stages[1]
        archived_xml=demo.ARCHIVE_ROOT/'after_direct'/'out.xml'
        self.assertTrue(archived_xml.is_file())
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'outputs';demo.export_all(out)
            jar=Path(d)/'rmc.jar';jar.touch()
            def fake_rmc(jar_arg,model_text,property_path,folder,timeout):
                self.assertEqual(jar_arg,jar)
                self.assertEqual(model_text,demo._model(stage))
                import shutil
                folder.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(archived_xml,folder/'out.xml')
                return folder/'out.xml'
            with patch.object(demo.rmc,'verify_one',side_effect=fake_rmc) as call:
                actual=demo.verify_stage(out,'discovery',1,jar)
            self.assertEqual(call.call_count,1)
            self.assertEqual(actual['verdict'],'assertion failed')
            self.assertEqual(actual['states'],18)
            self.assertEqual((actual['cut']['min_wait'],actual['cut']['max_wait']),(0,2))
            self.assertEqual(json.loads((out/'discovery/01_after_observation/verification.json').read_text())['source'],'FRESH_RMC_THIS_PC')
            rows=json.loads((out/'summary.json').read_text())['rows']
            row=next(x for x in rows if x['example']=='discovery' and x['stage']=='01_after_observation')
            self.assertEqual(row['evidence'],'FRESH_RMC_THIS_PC')

    def test_missing_jar_never_claims_fresh_rmc(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'outputs';demo.export_all(out)
            with self.assertRaises(FileNotFoundError):
                demo.verify_stage(out,'timed',0,Path(d)/'missing.jar')
            self.assertFalse((out/'timed/00_empty_direct/verification.json').exists())


if __name__=='__main__':unittest.main()
