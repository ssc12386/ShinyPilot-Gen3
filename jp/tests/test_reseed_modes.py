"""Regression cases for one new seed, automatic restarts, and safe cancellation."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import static_reseed as static
import wild_reseed as wild


class RestartSearch(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(auto_reseed=False, max_wait=60, prize=None, rom='ruby.gba')
        self.r = Mock()
        self.r.rom.code = 'AXVE'
        self.r.cfg = dict(calibration={}, check_seed=1, target='hoenn_starter',
                          species=283, tid=1, sid=2, level=5, prize_index=0)
        self.r.party.return_value = []
        self.r.c.seed.side_effect = [1, 2, 3, 4, 5]
        self.r.calibrate.side_effect = lambda: self.r.cfg.update(calibration={'trials': [{}]*8})

    def wild(self, search):
        with patch.object(wild, 'new_seeds', return_value=iter([10, 11, 12, 13])), \
                patch.object(wild.S, 'StaticRunner'), patch.object(wild.md, 'save_cfg'), \
                patch.object(wild, 'say'):
            return wild.repeat_wild(self.r, self.args, False, None, search)

    def test_single_empty_range_stops(self):
        search = Mock(return_value=0)
        self.assertEqual(self.wild(search), 0)
        search.assert_called_once_with(self.r)

    def test_auto_stops_on_first_nonempty_list(self):
        self.args.auto_reseed = True
        search = Mock(side_effect=[0, 0, 3])
        self.assertEqual(self.wild(search), 3)
        self.assertEqual(search.call_count, 3)
        self.assertEqual(self.r.cfg['boot_seed'], 12)
        self.r.hunt.assert_not_called()

    def test_bad_trial_never_makes_a_row(self):
        self.args.auto_reseed = True
        self.r.validate_rs_calibration.side_effect = [RuntimeError(), None]
        search = Mock(return_value=1)
        self.assertEqual(self.wild(search), 1)
        search.assert_called_once_with(self.r)
        self.assertEqual(self.r.cfg['boot_seed'], 11)

    def test_repeated_bad_trials_stop(self):
        self.args.auto_reseed = True
        self.r.validate_rs_calibration.side_effect = RuntimeError()
        search = Mock()
        with self.assertRaises(RuntimeError):
            self.wild(search)
        search.assert_not_called()
        self.assertEqual(self.r.calibrate.call_count, 3)

    def test_position_change_aborts(self):
        self.args.auto_reseed = True
        self.r.location.side_effect = [(0, 17, 4, 5), (0, 17, 3, 5)]
        with self.assertRaises(RuntimeError):
            self.wild(Mock())
        self.r.calibrate.assert_not_called()

    def test_static_manual_and_auto(self):
        for auto, calls in [(False, 1), (True, 2)]:
            self.args.auto_reseed = auto
            self.r.cfg['check_seed'] = 1
            self.r.refresh.side_effect = lambda *a, **kw: self.r.cfg.update(
                check_seed=self.r.cfg['check_seed']+1)
            search = Mock(side_effect=[0, 1])
            with patch.object(static, 'new_seeds', return_value=iter([10, 11, 12])), \
                    patch.object(static, 'player', return_value={'facing': 2}), \
                    patch.object(static, 'position'), patch.object(static.S, 'save_cfg'), \
                    patch.object(static.S, 'say'):
                static.repeat(self.r, self.args, None, search)
            self.assertEqual(search.call_count, calls)
            self.r.execute.assert_not_called()
