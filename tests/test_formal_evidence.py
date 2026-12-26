"""Archived model-checker evidence is verified, never synthesized as a fake run."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from rebeca_planner import formal_evidence as fe


class FormalEvidenceTests(unittest.TestCase):
    def test_archived_rmc_reports_have_correct_models_and_verdicts(self):
        data = fe._check_archived()
        rows = data['archived_models']
        self.assertEqual(len(rows), 4)
        self.assertEqual([rows[k]['result'] for k in (
            'before','after_direct','after_alternative','after_detour')],
            ['satisfied','assertion failed','assertion failed','satisfied'])
        self.assertEqual([rows[k]['states'] for k in (
            'before','after_direct','after_alternative','after_detour')],
            [79,18,43,115])
        self.assertEqual([rows[k]['transitions'] for k in (
            'before','after_direct','after_alternative','after_detour')],
            [91,24,49,127])
        self.assertEqual(rows['after_direct']['derived_certified_cut']['min_wait'],0)
        self.assertEqual(rows['after_direct']['derived_certified_cut']['max_wait'],2)

    def test_analytical_comparison_is_clearly_distinguished_from_rmc(self):
        ans = fe._analytical_comparison()
        self.assertEqual(ans['label'],'ANALYTICAL_ORACLE_ONLY')
        self.assertEqual((ans['naive_evaluations'],ans['guided_evaluations']), (5,3))
        self.assertEqual(ans['pruned_candidates'],2)

    def test_generate_reproducible_formal_html_and_source_diff(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)/'evidence'
            answer = fe.run(out)
            self.assertEqual(answer['status'],'ARCHIVED_RMC_EVIDENCE_VALIDATED')
            self.assertEqual(answer['fresh_rmc_models'],0)
            self.assertEqual(len(list((out/'models').glob('*.rebeca'))),6)
            html=(out/'index.html').read_text(encoding='utf-8')
            self.assertIn('Archived model sources exactly match the generator',html)
            self.assertIn('No new RMC calls were made',html)
            self.assertIn('assertion', html.lower())
            diff=(out/'model_before_after.diff').read_text(encoding='utf-8')
            self.assertIn('actualMoveTime >= 2',diff)
            self.assertTrue((out/'archived_rmc/after_direct/out.xml').is_file())
            lines=(out/'rmc_statistics.csv').read_text().splitlines()
            self.assertEqual(len(lines),5)
            doc=json.loads((out/'formal_report.json').read_text())
            self.assertIsNone(doc['fresh_rmc'])

    def test_invalid_rmc_jar_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/'run'
            with self.assertRaises(FileNotFoundError):
                fe.run(dest,Path(d)/'rmc_absent.jar')
            self.assertFalse(dest.exists())

    def test_compare_rmc_requires_rmc_jar(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                fe.run(Path(d)/'run',compare_rmc=True)

    def test_checksum_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            import shutil
            fixture=Path(d)/'fixture'
            shutil.copytree(fe.FIXTURE,fixture)
            changed=fixture/'archived_rmc/after_direct/out.xml'
            changed.write_bytes(changed.read_bytes()+b'\n<!--tampered-->\n')
            with patch.object(fe,'FIXTURE',fixture):
                with self.assertRaises(AssertionError):
                    fe._check_archived()

    def test_optional_rmc_path_requests_checker_and_checks_expected_verdicts(self):
        # External RMC is unavailable here; mock only its I/O boundary to prove
        # six independent checker calls are requested. NOT an RMC verification.
        with tempfile.TemporaryDirectory() as d:
            temp=Path(d)
            jar=temp/'rmc.jar'; jar.touch()
            outputs=[]
            def fake_verify(jar_arg, model_code, prop, folder, timeout):
                self.assertEqual(jar_arg,jar)
                self.assertIn('reactiveclass ObstacleField',model_code)
                folder.mkdir(parents=True,exist_ok=True)
                outputs.append(str(folder))
                report=folder/'out.xml'
                report.write_text('<mocked/>')
                return report
            def fake_parse(report,plan,case):
                unsafe=fe.m.analytical_unsafe(plan,case)
                return {'rmc_result':'assertion failed' if unsafe else 'satisfied',
                        'states':13,'transitions':14}
            with patch.object(fe.rmc,'verify_one',side_effect=fake_verify), \
                 patch.object(fe.m,'parse_report',side_effect=fake_parse):
                fresh=fe._run_rmc(temp/'output',jar,180)
            self.assertEqual(len(outputs),6)
            self.assertEqual(fresh['status'],'FRESH_RMC_CHECKS_SUCCEEDED')
            self.assertEqual(len(fresh['results']),6)

if __name__ == '__main__':
    unittest.main()
