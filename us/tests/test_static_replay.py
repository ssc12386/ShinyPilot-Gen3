"""Regression tests for selected static encounters and fresh reset traces."""
import os
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch

from automation import static_hunt as hunt
from rng.emerald_rng import advance
from rng.pokemon import is_shiny


class StaticReplay(unittest.TestCase):
    def setUp(self):
        self.origin = 0x7CE894D2
        self.wait = 51
        self.offset = 2
        self.pid, self.ivs = hunt.method1(advance(self.origin, self.wait+self.offset))
        self.r = object.__new__(hunt.StaticRunner)
        self.r.cfg = dict(check_seed=f"{self.origin:08X}", target="hoenn_starter",
                          calibration=dict(offset=self.offset), per_frame="1",
                          tid=33333, sid=9114, species=283, level=5, watch="02024000")
        self.r.trainer = Mock(return_value=(33333,9114))
        self.r.c = Mock()
        self.r.c.chain.return_value = [{}, {"seed": self.r.cfg["check_seed"]}]
        self.r.log = Mock()
        self.r.code = "AXVE"
        self.r.describe = Mock(return_value="trial")
        self.r.trial = Mock()
        self.stop = Mock(return_value=True)
        self.quiet = patch.object(hunt, "say")
        self.quiet.start()
        self.addCleanup(self.quiet.stop)

    def encounter(self, frame, press_shift=0, generation_shift=0, **override):
        press = advance(self.origin, frame+press_shift)
        pid, ivs = hunt.method1(advance(press, self.offset+generation_shift))
        mon = dict(pid=pid, ivs=ivs, species=283, level=5, tid=33333, sid=9114)
        mon.update(override)
        return press, mon, 2

    def run_trial(self, sequence):
        self.r.trial.side_effect = sequence
        return self.r.execute(self.wait, stop_bridge=self.stop)

    def test_early_and_late_real_presses(self):
        for shift in (-2,-1,1,2):
            with self.subTest(shift=shift):
                rec = self.run_trial([self.encounter(self.wait, shift), self.encounter(self.wait-shift, shift)])
                self.assertTrue(rec["success"])
                self.assertEqual(rec["executed_wait"], self.wait-shift)
                self.assertEqual(rec["actual_pid"], f"{self.pid:08X}")
                self.assertEqual(rec["actual_ivs"], rec["pred_ivs"])

    def test_joint_press_and_generation_drift(self):
        rec = self.run_trial([self.encounter(51,1,2), self.encounter(48,1,2)])
        self.assertTrue(rec["success"])
        self.assertEqual(rec["executed_wait"], 48)

    def test_compensating_advances_preserve_the_exact_target(self):
        rec = self.run_trial([self.encounter(51,1,-1)])
        self.assertTrue(rec["success"])
        self.assertEqual(rec["retry_count"], 0)

    def test_do_not_guess_when_trace_skipped_the_required_seed(self):
        sched = [advance(self.origin, n) for n in range(80)]
        sched[50] = sched[49]
        self.r._sched = lambda: sched
        self.assertIsNone(self.run_trial([self.encounter(51,1)]))

    def test_irregular_schedule_uses_actual_frame_index(self):
        sched = [advance(self.origin, n) for n in range(80)]
        sched[49] = sched[50]
        sched[50] = sched[51]
        self.r._sched = lambda: sched
        rec = self.run_trial([self.encounter(51,1), self.encounter(50,1)])
        self.assertEqual(rec["executed_wait"], 49)
        self.assertTrue(rec["success"])

    def test_unknown_pid_ivs_and_large_drift_never_change_target(self):
        for result in [self.encounter(51, 18), self.encounter(51, 1, ivs=self.ivs),
                       self.encounter(51, species=280), self.encounter(51, level=4),
                       self.encounter(51, sid=1234), (self.origin,None,0)]:
            self.assertIsNone(self.run_trial([result]))
        self.stop.assert_not_called()

    def test_bounded_retries_do_not_revisit_failed_frames(self):
        self.assertIsNone(self.run_trial([self.encounter(51, 1), self.encounter(50, 1, 1),
                                          self.encounter(49, -1)]))
        self.assertEqual([c[0][1] for c in self.r.trial.call_args_list], [51,50,49])

    def test_changed_trainer_is_blocked_before_press(self):
        self.r.trainer.return_value = (1,2)
        with self.assertRaises(RuntimeError):
            self.run_trial([])
        self.r.trial.assert_not_called()

    def test_other_shiny_is_preserved_without_claiming_a_hit(self):
        shiny = 33333 ^ 9114
        self.assertTrue(is_shiny(shiny,33333,9114))
        self.assertNotEqual(shiny, self.pid)
        rec = self.run_trial([self.encounter(51, pid=shiny)])
        self.assertFalse(rec["success"])
        self.assertTrue(rec["protected"])
        self.r.c.call.assert_any_call("SAVE", hunt.SLOT_SUCCESS)
        self.stop.assert_called_once()

    def test_save_and_log_failures_do_not_reload_over_a_live_hit(self):
        self.r.c.call.side_effect = [hunt.BridgeError("save"), {}]
        self.r.log.write.side_effect = OSError("disk")
        rec = self.run_trial([self.encounter(51)])
        self.assertTrue(rec["success"] and rec["save_failed"])
        self.stop.assert_called_once()

    def test_fresh_capture_ignores_previous_trace_for_same_seed(self):
        with tempfile.TemporaryDirectory() as root, patch.object(hunt, "ROOT", root):
            os.makedirs(os.path.join(root, "work"))
            cache = os.path.join(root, "work", f"static_AXVE_{self.origin:08X}.bin")
            with open(cache, "wb") as f:
                f.write(struct.pack("<5I", *([self.origin]*5)))
            actual = [advance(self.origin,i) for i in range(5)]
            self.r._trace = Mock(return_value=actual)
            self.assertEqual(self.r.schedule(4, True), (self.origin, actual))
            self.r._trace.assert_called_once()
            self.r.cfg.update(per_frame="recorded", sched_len=20)
            with self.assertRaises(RuntimeError):
                self.r._sched()

    def test_long_wait_retry_only_plays_the_last_frames(self):
        del self.r.trial
        self.r.hold = lambda key: 1
        cmd = hunt.T["hoenn_starter"]
        seen = []
        def respond(*args, **kwargs):
            seen.append(args)
            return [dict(seed="00000200", frames="2", data="00"*100) for a in args]
        self.r.c.chain.side_effect = respond
        anchor = {}
        self.r.trial(cmd, 800000, 0, anchor)
        self.r.trial(cmd, 799999, 0, anchor)
        self.r.trial(cmd, 800002, 0, anchor)
        self.assertEqual(seen[0][1:5], ("IDLE 799968", "SEED", "MSAVE static_tail", "IDLE 32"))
        self.assertEqual(seen[1][:2], ("MLOAD static_tail", "IDLE 31"))
        self.assertEqual(seen[2][:2], ("MLOAD static_tail", "IDLE 34"))
        anchor["seed"] = "DEADBEEF"
        with self.assertRaises(RuntimeError):
            self.r.trial(cmd, 800001, 0, anchor)

    def test_release_or_pause_on_every_selectable_static_target(self):
        for code in hunt.CODES:
            self.assertTrue(hunt.targets_for(code))
            for spec in hunt.targets_for(code):
                for shiny in (False, True):
                    for auto in (False, True):
                        with self.subTest(code=code, target=spec["key"], shiny=shiny, auto=auto):
                            sid = (self.pid >> 16) ^ (self.pid & 65535) ^ (0 if shiny else 512)
                            species = spec.get("species") or 1
                            if not isinstance(species, int):
                                species = 1
                            self.r.cfg.update(target=spec["key"], species=species, tid=0, sid=sid)
                            self.r.code = code
                            self.r.trainer.return_value = (0,sid)
                            self.r.c.call.reset_mock()
                            self.stop.reset_mock()
                            self.r.trial.return_value = self.encounter(self.wait, species=species, tid=0, sid=sid)
                            rec = self.r.execute(self.wait, release_on_shiny=auto, stop_bridge=self.stop)
                            self.assertTrue(rec["success"])
                            self.assertEqual(rec["shiny"], shiny)
                            self.assertEqual(self.r.c.call.call_args_list[0][0], ("SAVE", hunt.SLOT_SUCCESS))
                            expected = "QUIT" if auto and shiny else "PAUSE ; QUIT"
                            self.assertEqual(self.r.c.call.call_args_list[1][0], ("RELEASE ; PASS 1 ; " + expected,))
                            self.stop.assert_called_once()

    def test_stop_timeout_keeps_the_encounter(self):
        self.stop.side_effect = OSError("failed to confirm")
        self.r.c.call.side_effect = [{}, hunt.BridgeError("timeout")]
        result = self.run_trial([self.encounter(self.wait)])
        self.assertTrue(result["success"])
        self.assertEqual(self.r.c.call.call_count, 2)
        self.stop.assert_called_once()
