"""Fishing model against casts recorded live (tools/fish_lab.py, 2026-11-30):
press seed (SELECT) -> dots per round, bite, and the hooked Pokemon."""
import os
import unittest

from rng import fishing_model as FM
from rng.pokemon import fmt_ivs

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# (code, rod, press, dots, pid, ivs, species)   pid None = no bite
CASTS = [
    ("BPEJ", FM.SUPER, 0xDCF4A791, [4, 7], "BC0A582C", "29/3/4/30/27/16", 326),
    ("BPEJ", FM.SUPER, 0xCEE5D39E, [4, 6], "578D15A8", "24/22/5/4/7/8", 326),
    ("BPEJ", FM.SUPER, 0x5DB35A24, [7], None, None, None),
    ("BPEJ", FM.GOOD, 0x9EFD334F, [7, 4], "281BC9F6", "22/5/18/6/8/16", 118),
    ("BPEJ", FM.GOOD, 0x56B52854, [10, 8, 9], "8AC8CB5B", "12/5/24/23/5/10", 326),
    ("BPEJ", FM.GOOD, 0x4F4FCB83, [9], None, None, None),
    ("AXVJ", FM.SUPER, 0x18C98FFC, [8, 4, 8], "05297152", "31/13/23/11/6/24", 326),
    ("AXVJ", FM.SUPER, 0xE8900EB5, [7, 10, 1, 3, 4, 10], "B5E307D4", "27/23/12/25/10/11", 326),
    ("AXVJ", FM.SUPER, 0x57C7DCD7, [10], None, None, None),
    ("BPRJ", FM.OLD, 0x939EBD32, [5], "B2CCFF90", "9/16/22/2/31/12", 129),
    ("BPRJ", FM.OLD, 0x7A9072C3, [9], "8D428066", "29/11/18/23/13/29", 129),
    ("BPRJ", FM.OLD, 0x95174715, [10], None, None, None),
]


class FishingModel(unittest.TestCase):
    def test_recorded_casts(self):
        for code, rod, press, dots, pid, ivs, species in CASTS:
            with self.subTest(code=code, press=f"{press:08X}"):
                s, p = FM.predict(press, rod, code, 0, 0, None)
                self.assertEqual(s.dots, dots)
                self.assertEqual(s.ok, pid is not None)
                if pid:
                    self.assertEqual(f"{p.pid:08X}", pid)
                    self.assertIn(ivs, [fmt_ivs(v.ivs) for v in p.variants])

    def test_slots_per_rod(self):
        self.assertEqual([FM.fish_slot(v, FM.OLD) for v in (0, 69, 70, 99)], [0, 0, 1, 1])
        self.assertEqual([FM.fish_slot(v, FM.GOOD) for v in (59, 60, 79, 80)], [2, 3, 3, 4])
        self.assertEqual([FM.fish_slot(v, FM.SUPER) for v in (39, 40, 94, 95, 98, 99)], [5, 6, 7, 8, 8, 9])

    def test_species_from_rom_table(self):
        rom = os.path.join(ROOT, "work", "emerald_jp.gba")
        if not os.path.exists(rom):
            self.skipTest("no Emerald ROM")
        from rng.rom_data import RomData
        table = RomData(rom).fishing_table(0, 17)          # Route 102
        s, p = FM.predict(0xDCF4A791, FM.SUPER, "BPEJ", 0, 0, table)
        self.assertEqual(p.species, 326)
        self.assertEqual(p.level, 33)


if __name__ == "__main__":
    unittest.main()
