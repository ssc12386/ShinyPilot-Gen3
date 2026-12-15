"""Offline checks for 御三家刷闪 (values observed live in VBA-RR, see
logs/starter_*.jsonl): the starter is Method 1 from the seed at the A press on
"げんきが いいぞ!" advanced twice."""
import os
import unittest

from app_paths import ROOT
from automation import starter as S
from rng.emerald_rng import advance
from rng.pokemon import fmt_ivs
from rng.shiny_search import Criteria

# (press seed, PID, IVs hp/atk/def/spa/spd/spe, TID, SID, shiny) - real presses
LIVE = [
    (0x29DD7C24, 0x3AD330C8, "23/12/28/26/14/26", 2326, 777, True),     # FireRed, shiny Bulbasaur/Squirtle/Charmander
    (0x0DE843EB, 0x69506348, "31/11/8/29/25/31", 2326, 777, True),      # FireRed, shiny Bulbasaur
    (0x9F8B014D, 0x5D5F5746, "12/25/10/28/24/30", 2326, 777, True),     # FireRed main.py run, shiny Charmander
    (0x799D8ED2, 0x03EDC043, "10/8/28/24/2/13", 2326, 777, False),      # FireRed calibration press
    (0xD1502348, 0x9D33642B, "14/4/16/28/23/28", 25946, 40000, True),   # LeafGreen, all three balls
    (0x5690DCB6, 0x2F11ADD0, "16/10/19/24/31/29", 25946, 40000, False), # LeafGreen Squirtle
    (0xB2C8F6EA, 0x1903E01D, "0/6/17/26/8/6", 25946, 40000, True),      # LeafGreen main.py run
]


class StarterTests(unittest.TestCase):
    def test_live_presses(self):
        for press, pid, ivs, tid, sid, shiny in LIVE:
            p, v = S.method1(advance(press, S.OFFSET))
            self.assertEqual(p, pid)
            self.assertEqual(fmt_ivs(v), ivs)
            pred = S.Pred(p, v, tid, sid, 4, 31)
            self.assertEqual(pred.shiny, shiny)

    def test_iter_targets_counts_frames_from_checkpoint(self):
        check = 0xFF3FE0BE                 # FireRed checkpoint seed of the 10734 / 24835 hits
        got = [(w, f"{p.pid:08X}") for w, _, p in
               S.iter_targets(check, 2, 0, 30000, Criteria(shiny=True), 2326, 777, 1, 31)]
        self.assertEqual(got[:3], [(10734, "3AD330C8"), (22187, "5BCB51D2"), (24835, "69506348")])

    def test_criteria(self):
        rows = list(S.iter_targets(0x12345678, 2, 0, 5000, Criteria(nature=3, gender="F", min_ivs={"atk": 20}),
                                   1, 2, 4, 31))
        self.assertTrue(rows)
        for _, _, p in rows:
            self.assertEqual(p.nature, 3)
            self.assertEqual(p.gender, "F")
            self.assertGreaterEqual(p.ivs["atk"], 20)
            self.assertLess(p.pid & 0xFF, 31)

    def test_unavailable_reason(self):
        snap = {"code": "BPRJ", "ready_id": "a", "ready": "1", "check": "2", "save": "3", "calibration": "4"}
        self.assertEqual(S.unavailable_reason(snap, dict(snap)), "")
        self.assertTrue(S.unavailable_reason(snap, dict(snap, check="x")))
        self.assertTrue(S.unavailable_reason(None, snap))

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, "work", "starter_lab", "fr_lab_test.sav")), "test save")
    def test_empty_party_frlg_save(self):
        from automation.save_info import read_save
        info = read_save(os.path.join(ROOT, "work", "starter_lab", "fr_lab_test.sav"))
        self.assertEqual(info["engine"], "frlg")
        self.assertEqual(info["map"], S.LAB)
        self.assertEqual(info["party"], [])


if __name__ == "__main__":
    unittest.main()
