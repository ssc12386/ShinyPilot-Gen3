"""Offline checks for 定点刷闪 (automation/static_hunt.py) against the live
presses recorded in tests/data/static_live.json (tools/static_testdata.py)."""
import json
import os
import unittest

from app_paths import ROOT
from automation import static_hunt as S
from automation.starter import method1
from rng.emerald_rng import advance
from rng.pokemon import fmt_ivs

DATA = os.path.join(ROOT, "tests", "data", "static_live.json")


class StaticTests(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(DATA), "no live data")
    def test_live_presses_are_method1(self):
        with open(DATA, encoding="utf-8") as source:
            rows = json.load(source)
        self.assertGreater(len(rows), 40)
        for r in rows:
            pid, ivs = method1(advance(int(r["press"], 16), r["offset"]))
            self.assertEqual(f"{pid:08X}", r["pid"], r)
            self.assertEqual(fmt_ivs(ivs), r["ivs"], r)

    def test_targets_well_formed(self):
        objs = set()
        for t in S.T.values():
            self.assertIn(t["kind"], ("battle", "gift", "egg", "roamer"))
            for code in t.get("codes", S.FRLG_CODES):
                if t["key"] in S.TV_ROAMERS:
                    self.assertIn(code, S.TV_MENU_HANDLER)
                    self.assertEqual(t["kind"], "roamer")
                    self.assertEqual(t["color_key"], "UP" if t["key"] == "roaming_latias" else "DOWN")
                else:
                    self.assertTrue(S.place_of(t, code), (t["key"], code))
                for o in S.objs_of(t, code):
                    self.assertNotIn((code, o), objs, t["key"])       # one object = one target
                    objs.add((code, o))
            for flag, want, why in t.get("need", []):
                self.assertTrue(0 <= flag < 0x900 and want in (0, 1) and why)
        self.assertEqual(len(S.PRIZES["BPRJ"]), 5)
        self.assertEqual(len(S.PRIZES["BPGJ"]), 5)

    def test_hoenn_starter(self):
        for code in S.RSE_CODES:
            keys = [t["key"] for t in S.targets_for(code)]
            self.assertIn("hoenn_starter", keys)
            self.assertIn("regirock", keys)
            self.assertEqual("johto_starter" in keys, code == "BPEJ")
            self.assertEqual("groudon_r" in keys, code == "AXVJ")
            self.assertEqual("kyogre_s" in keys, code == "AXPJ")
            self.assertEqual([sp for sp, _ in S.choices(code)], [277, 280, 283])
            ram = S.RAMS[code]
            self.assertTrue(ram.get("sb1") or ram.get("sb1_ptr"))
        self.assertNotIn("hoenn_starter", [t["key"] for t in S.targets_for("BPRJ")])
        self.assertEqual(len(S.choices("BPGJ")), 5)

    def test_unavailable_reason(self):
        snap = {"code": "BPRJ", "ready_id": "a", "target": "zapdos", "ready": "1", "check": "2", "save": "3",
                "calibration": "4"}
        self.assertEqual(S.unavailable_reason(snap, dict(snap)), "")
        self.assertTrue(S.unavailable_reason(snap, dict(snap, target="mewtwo")))


if __name__ == "__main__":
    unittest.main()
