import unittest
from automation.target_status import unavailable_reason


class TestTargetStatus(unittest.TestCase):
    def test_same_snapshot_remains_available_after_live_frames_advance(self):
        saved={'code':'BPRJ','ready_id':'abc','state':'s','save':'p','calibration':'c'}
        current=dict(saved, live_frame=5000)
        self.assertEqual(unavailable_reason(saved,current),'')

    def test_each_changed_dependency_disables_target(self):
        saved={'code':'BPRJ','ready_id':'abc','state':'s','save':'p','calibration':'c'}
        for key in saved:
            with self.subTest(key=key):
                current=dict(saved);current[key]='changed'
                self.assertTrue(unavailable_reason(saved,current))

    def test_missing_state_or_unverified_target_is_unavailable(self):
        self.assertTrue(unavailable_reason(None,{}))
        self.assertEqual(unavailable_reason({'state':'s'},{'error':'missing'}),'missing')
