"""Pure dashboard explanation and replay regression (no display/RMC required)."""
from __future__ import annotations

import unittest
from rebeca_planner import dashboard_engine as de, multiwait as mw, model


class DashboardExplanations(unittest.TestCase):
    def test_waiting_message_follows_real_timestamps(self):
        h = de.ModelHistory()
        h.update_waits((0,2,0))
        r=h.active
        self.assertEqual(de.movement_timeline(r,0,0),[0,1,2,5,6])
        at3=de.replay_explanation(r,3,0,0)
        self.assertEqual(at3['position'],[2,2])
        self.assertFalse(at3['collision'])
        self.assertEqual(at3['intentional_wait_before_next_move'],2)
        self.assertEqual(at3['remaining_ticks'],2)
        self.assertIn('WAITING',at3['explanation'])
        self.assertIn('w3=2',at3['explanation'])
        at5=de.replay_explanation(r,5,0,0)
        self.assertEqual(at5['position'],[3,2])
        self.assertNotIn('WAITING',at5['explanation'])

    def test_active_collision_is_explicit(self):
        h=de.ModelHistory()
        h.add_hazard(3,2,2,4)
        at3=de.replay_explanation(h.active,3,0,0)
        self.assertTrue(at3['collision'])
        self.assertIn('COLLISION',at3['explanation'])
        self.assertEqual(len(at3['active_hazards_at_position']),1)

    def test_explanation_tracks_hazard_and_temporal_repair(self):
        h=de.ModelHistory()
        h.add_hazard(3,2,2,4)
        h.update_waits((0,2,0))
        change=de.revision_explanation(h.active,h.revisions[1])
        self.assertIn('TEMPORAL REPAIR',change)
        self.assertIn('w3: 0 → 2',change)
        self.assertIn('RMC has not certified',change)
        hazard=de.revision_explanation(h.revisions[1],h.revisions[0])
        self.assertIn('MODEL UPDATE: added cell (3,2)',hazard)

    def test_oracle_witness_is_not_rmc_certified(self):
        h=de.ModelHistory()
        h.add_hazard(3,2,2,4)
        rev=h.active
        oracle=mw.oracle_verifier(rev.candidate(),rev.case())
        de.set_verification(rev,oracle,'ORACLE_ONLY_NOT_RMC',h.max_wait)
        explanation=de.revision_explanation(rev,h.revisions[0])
        self.assertIn('ANALYTICAL/ORACLE ONLY',explanation)
        self.assertIn('ORACLE-SUGGESTED',explanation)
        self.assertNotIn('RMC VERDICT:',explanation)

    def test_validated_rmc_duration_is_recorded_from_guided_result(self):
        h=de.ModelHistory()
        rev=h.active
        synthetic={'rmc_result':'satisfied', 'states':79,
                   'transitions':91, 'seconds':6.75,
                   'report':'mock out.xml'}
        de.set_verification(rev,synthetic,'FRESH_RMC',h.max_wait)
        self.assertEqual(rev.rmc_seconds,6.75)
        self.assertEqual(rev.rmc_states,79)
        self.assertIn('6.750s',de.revision_explanation(rev))

    def test_nontime_rmc_duration_rejected(self):
        h=de.ModelHistory()
        data={'rmc_result':'satisfied','states':1,'transitions':1,'seconds':-5}
        with self.assertRaises(ValueError):
            de.set_verification(h.active,data,'FRESH_RMC',h.max_wait)

    def test_selected_delays_change_timeline_but_not_analytical_scope(self):
        h=de.ModelHistory()
        h.update_waits((0,2,0))
        self.assertEqual(de.movement_timeline(h.active,2,1),[0,1,5,8,9])
        out=de.replay_explanation(h.active,5,2,1)
        self.assertEqual(out['trace_scope'],'ONE_DELAY_REALIZATION_NOT_UNIVERSAL_RMC')


if __name__=='__main__':
    unittest.main()
