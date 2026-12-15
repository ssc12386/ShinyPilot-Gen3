"""FRLG Tanoby Chambers: Unown letter forced by the slot (rng/unown.py)."""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from rng.emerald_rng import LCRNG
from rng.encounter_predictor import generate_wild, land_slot
from rng.pokemon import ivs_from_words
from rng.unown import LETTER_SLOTS, chamber, letter_of, with_letters, letter_choices, UNOWN

TABLE = [(UNOWN, 25, 25, 255)] * 12


def reference(seed, letters):
    """pokefirered call order written out: slot, level, then
    pid = (Random() << 16) | Random() until the letter fits, IV1, IV2."""
    r = LCRNG(seed)
    slot = land_slot(r.next16())
    r.next16()
    while True:
        hi = r.next16()
        lo = r.next16()
        pid = (hi << 16) | lo
        if letter_of(pid) == letters[slot]:
            break
    iv1, iv2 = r.next16(), r.next16()
    return slot, pid, ivs_from_words(iv1, iv2)


class TestUnown(unittest.TestCase):
    def test_letter_formula(self):
        self.assertEqual(letter_of(0), 0)
        self.assertEqual(letter_of(0x03030303), 255 % 28)
        self.assertEqual(letter_of(0x00000001), 1)
        self.assertEqual(letter_of(0x00000100), 4)

    def test_chambers(self):
        self.assertEqual(chamber("BPRJ", 2, 27), 0)
        self.assertEqual(chamber("BPGJ", 2, 33), 6)
        self.assertIsNone(chamber("BPRJ", 2, 34))
        self.assertIsNone(chamber("BPEJ", 2, 27))
        self.assertEqual(with_letters("BPEJ", 2, 27, TABLE), TABLE)
        t = with_letters("BPRJ", 2, 28, TABLE)
        self.assertEqual([e[4] for e in t], list(LETTER_SLOTS[1]))
        self.assertEqual(letter_choices(t)[0], (2, [0, 1, 2]))

    def test_generation(self):
        for c in range(7):
            t = with_letters("BPRJ", 2, 27 + c, TABLE)
            for seed in range(1, 2 ** 32, 2 ** 32 // 97):
                g = generate_wild(seed, 0, 0, t)
                slot, pid, ivs = reference(seed, LETTER_SLOTS[c])
                self.assertEqual((g.slot, g.pid, g.ivs), (slot, pid, ivs))
                self.assertEqual(letter_of(g.pid), LETTER_SLOTS[c][g.slot])
                self.assertEqual(g.nature, g.pid % 25)
                self.assertEqual(g.letter, LETTER_SLOTS[c][g.slot])

    def test_plain_unown_elsewhere_unchanged(self):
        for seed in range(1, 2 ** 32, 2 ** 32 // 51):
            self.assertEqual(generate_wild(seed, 0, 0, TABLE).pid % 25,
                             generate_wild(seed, 0, 0, TABLE).nature)


# Recorded live (tools/unown_lab.py, BPRJ, Liptoo Chamber (2, 28), FLAG 0x849
# set in a test copy, TID/SID 60624/50930, 2026-12-01): (press_seed, pid, ivs)
LIVE = [("73222EBE", "707777EB", "20/9/28/26/22/10"), ("2EAAD553", "180C88DA", "31/0/28/4/2/19"),
        ("5174FACC", "357105C2", "3/14/0/12/9/24"), ("726079F9", "180C88DA", "31/0/28/4/2/19"),
        ("A98B59EA", "AB30D97A", "7/14/25/23/7/3"), ("525FD2EF", "180C88DA", "31/0/28/4/2/19"),
        ("9631F798", "DCC3FA6B", "28/10/29/29/28/29"), ("CF46D1B5", "180C88DA", "31/0/28/4/2/19")]


class TestLiveUnown(unittest.TestCase):
    def test_recorded(self):
        from rng.emerald_rng import advance
        from rng.pokemon import fmt_ivs
        from rng.rom_data import RomData
        from rng import sweet_scent_model as model
        rom = os.path.join(ROOT, "work", "firered_jp.gba")
        if not os.path.exists(rom):
            self.skipTest("no ROM")
        slots = with_letters("BPRJ", 2, 28, RomData(rom).land_table(2, 28))
        for press, pid, ivs in LIVE:
            p = model.predict(advance(int(press, 16), 264), 60624, 50930, slots, model.profile_for("BPRJ"))
            self.assertTrue(p.reliable, press)
            self.assertTrue(any(f"{v.pid:08X}" == pid and fmt_ivs(v.ivs) == ivs for v in p.variants), press)
            self.assertEqual(LETTER_SLOTS[1][p.slot], letter_of(int(pid, 16)), press)


if __name__ == "__main__":
    unittest.main()
