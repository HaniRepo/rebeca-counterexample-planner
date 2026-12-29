"""Regression: RMC runner's cwd requires absolute paths from the profiler.

Uses fake XML.  This test does not claim that RMC actually ran.
"""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

EXP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXP))
import common
from rebeca_planner import multiwait as mw, rmc


class RmcAbsolutePathsTest(unittest.TestCase):
    def test_relative_paths_become_absolute_before_rmc(self):
        case, paths, _ = common.load_world(EXP/'scenarios'/'temporary.json')
        candidate = mw.MultiWaitCandidate('direct', (0, 2, 0), tuple(paths[0]))
        # Put a TEMP directory under the current cwd to produce relative paths.
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            base = Path(tmp).relative_to(Path.cwd())
            jar = base/'mock-rmc.jar'
            jar.write_bytes(b'Not a real JAR; no RMC executed')
            prop = base/'collision.property'
            prop.write_text(rmc.PROPERTY)
            folder = base/'nested'/'candidate'

            def fake_verify(jar_arg, model, prop_arg, folder_arg, timeout):
                self.assertTrue(jar_arg.is_absolute(), jar_arg)
                self.assertTrue(prop_arg.is_absolute(), prop_arg)
                self.assertTrue(folder_arg.is_absolute(), folder_arg)
                self.assertEqual(jar_arg, jar.resolve())
                self.assertEqual(prop_arg, prop.resolve())
                self.assertEqual(folder_arg, folder.resolve())
                self.assertTrue(model.strip().startswith('reactiveclass') or 'reactiveclass' in model)
                folder_arg.mkdir(parents=True, exist_ok=True)
                xml = folder_arg/'out.xml'
                xml.write_text(
                    '<model-checking-report>'
                    '<checked-property><result>satisfied</result></checked-property>'
                    '<system-info><reached-states>4</reached-states>'
                    '<reached-transitions>5</reached-transitions></system-info>'
                    '</model-checking-report>', encoding='utf-8'
                )
                return xml

            with patch.object(common.rmc, 'verify_one', side_effect=fake_verify):
                verdict = common.profile_rmc(candidate, case, jar, prop, folder, 30)
            self.assertEqual(verdict['rmc_result'], 'satisfied')
            self.assertEqual(verdict['states'], 4)


if __name__ == '__main__':
    unittest.main()
