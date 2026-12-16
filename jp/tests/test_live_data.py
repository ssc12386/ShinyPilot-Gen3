"""Regression tests built from REAL encounters recorded in the emulator.

Each case: the seed at the A-press frame and the Pokemon that actually
appeared. The calibrated model must reproduce PID and IVs exactly.
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from rng.emerald_rng import advance
from rng.sweet_scent_model import predict, DEFAULT_OFFSET
from rng.pokemon import fmt_ivs

TID, SID = 21414, 19477

# (press_seed, pid, ivs HP/Atk/Def/SpA/SpD/Spe) recorded live on BPEJ / VBA-RR
LIVE = [
    ("449BE09E", "5EAE8426", "4/13/7/0/12/1"),        # 22 PID rerolls
    ("886BFF97", "E64A43EC", "12/30/27/5/28/21"),     # acceptance test 1 (Marill)
    ("FBE52D5C", "247D3BC9", "13/8/30/20/31/22"),     # shiny Poochyena (session 1)
    ("B25698D6", "9B8C843B", "21/5/22/12/19/6"),      # shiny Wurmple (cold run)
]


class TestLiveEncounters(unittest.TestCase):
    def test_recorded_hits(self):
        for press, pid, ivs in LIVE:
            p = predict(advance(int(press, 16), DEFAULT_OFFSET), TID, SID)
            self.assertEqual(f"{p.pid:08X}", pid, press)
            self.assertEqual(fmt_ivs(p.ivs), ivs, press)

    def test_firered_hits(self):
        from rng.sweet_scent_model import profile_for
        prof = profile_for("BPRJ")
        # (press_seed, pid, ivs) recorded live on BPRJ (TID 60624 / SID 50930)
        for press, pid, ivs in [("0FF41CC7", "13A41468", "8/5/10/7/16/15"),     # predicted Rattata
                                ("2B5F533D", "B6183497", "29/29/26/3/5/5"),      # long loop (119 calls)
                                ("375093E5", "E35072CF", "29/9/15/22/31/31"),    # long loop (79 calls)
                                ("46745A9A", "FC590281", "3/22/21/3/7/13"),      # Route 3 predicted Jigglypuff
                                ("97678D41", "E264C842", "12/2/21/16/16/14")]:   # shiny Pidgey (Route 2)
            p = predict(advance(int(press, 16), prof["offset"]), 60624, 50930, None, prof)
            self.assertTrue(p.reliable, press)
            self.assertTrue(any(f"{v.pid:08X}" == pid and fmt_ivs(v.ivs) == ivs for v in p.variants), press)

    def test_calibration_trials(self):
        path = os.path.join(ROOT, "config", "addresses_BPEJ.json")
        if not os.path.exists(path):
            self.skipTest("no calibration recorded yet")
        with open(path, encoding="utf-8") as source:
            cal = json.load(source).get("calibration")
        if not cal:
            self.skipTest("No local calibration trials")
        if cal.get("method") == "fish":
            self.skipTest("last calibration was a fishing spot (tests/test_fishing.py)")
        from rng.lead import from_cfg
        lead = from_cfg(cal.get("lead"))
        self.assertTrue(cal["trials"])
        for row in cal["trials"]:
            with self.subTest(seed=row["press_seed"]):
                offset = row.get("offset", cal["offset"])
                self.assertIsInstance(offset, int)
                pred = predict(advance(int(row["press_seed"], 16), offset), TID, SID, lead=lead)
                # A boundary trial can generate the second interrupt variant.
                # The *same* variant must account for both the PID and all six IVs.
                self.assertIn((row["pid"], row["ivs"]),
                              [(f"{v.pid:08X}", fmt_ivs(v.ivs)) for v in pred.variants])


if __name__ == "__main__":
    unittest.main()
