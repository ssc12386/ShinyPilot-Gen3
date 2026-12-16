"""Route 119 hook calibration, including an interrupted Emerald PID roll."""
import unittest
from types import SimpleNamespace

from automation.fishing import FishingRunner
from rng.emerald_rng import advance
from rng import fishing_model as FM


class Route119Calibration(unittest.TestCase):
    def setUp(self):
        r = self.runner = object.__new__(FishingRunner)
        r.rom = SimpleNamespace(gender_ratio=lambda species: 127)
        r.cfg = {"fishing": {"rod": FM.SUPER}}
        r.tid, r.sid = 21414, 19477
        # Captured on BPEJ. The tenth frame has a 211-call prediction,
        # and the actual PID differs. The next low roll is frame 12.
        self.trace = [advance(0x36DB56FD, i) for i in range(19)]
        self.samples = {}
        for wait, level, pid, ivs in (
            (4, 24, 0xD34CF105, (26, 22, 29, 6, 18, 2)),
            (6, 25, 0x9CFBF421, (4, 9, 13, 3, 17, 0)),
            (10, 21, 0x95DC9D8D, (26, 31, 11, 17, 22, 5)),
            (12, 24, 0xBD019839, (12, 26, 20, 21, 14, 25)),
        ):
            self.samples[wait] = dict(tid=r.tid, sid=r.sid, species=328, level=level,
                                      pid=pid, ivs=dict(zip(("hp", "atk", "def", "spa", "spd", "spe"), ivs)))
        r._confirm119 = lambda seed, wait: self.samples[wait]

    def test_replaces_unreliable_roll_with_real_match(self):
        r = self.runner
        uncertain = r._predict119(self.trace[10], [], None, 5, True)
        self.assertFalse(uncertain.reliable)
        self.assertFalse(FM.matches(uncertain, self.samples[10], r.tid, r.sid))
        offset, trials, special = r._calibrate119_group(self.trace, [], None, True)
        self.assertEqual((offset, special), (5, True))
        self.assertEqual([t["delay"] for t in trials], [4, 6, 12])

    def test_uncertain_match_cannot_count_as_third(self):
        r = self.runner
        pred = r._predict119(self.trace[10], [], None, 5, True)
        self.samples[10].update(pid=pred.variants[0].pid, ivs=pred.variants[0].ivs)
        with self.assertRaisesRegex(RuntimeError, "119"):
            r._calibrate119_group(self.trace[:-1], [], None, True)

    def test_do_not_ignore_contradictions(self):
        for wait, field in ((4, "pid"), (10, "tid"), (10, "species"), (10, "level")):
            with self.subTest(wait=wait, field=field):
                sample = self.samples[wait]
                sample[field] ^= 1
                with self.assertRaisesRegex(RuntimeError, "119"):
                    self.runner._calibrate119_group(self.trace, [], None, True)
                sample[field] ^= 1

    def test_ambiguous_offset_must_fail(self):
        r = self.runner
        predict = r._predict119
        r._predict119 = lambda press, slots, lead, delay, special: predict(press, slots, lead, 5, special)
        with self.assertRaisesRegex(RuntimeError, "119"):
            r._calibrate119_group(self.trace, [], None, True)
