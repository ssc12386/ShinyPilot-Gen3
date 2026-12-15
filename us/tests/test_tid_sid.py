"""Offline checks for the 表里ID刷取 helpers on the US ROMs (values observed
in VBA-RR: keyboards measured with tools/tid_kbmap.py, names read back from
SaveBlock2, live runs in work/us_tests/tid_*.txt)."""
import unittest

from automation.tid_sid import (CHARCODE, GAMES, button_col, decode_name, encode_name, keyboard_pages, lc_next,
                                name_keys, page_label)

US = ("BPRE", "BPGE", "BPEE", "AXVE", "AXPE")


class TidSidTests(unittest.TestCase):
    def test_charcodes(self):
        # international charset, as stored for "Red1!" (live run, FireRed)
        self.assertEqual(encode_name("Red1!"), bytes.fromhex("ccd9d8a2abffffff"))
        self.assertEqual(decode_name(bytes.fromhex("ccd9d8a2abffffff")), "Red1!")
        self.assertEqual(CHARCODE["A"], 0xBB)
        self.assertEqual(CHARCODE["a"], 0xD5)
        self.assertEqual(CHARCODE["0"], 0xA1)

    def test_keyboards(self):
        for code in US:
            pages = keyboard_pages(code)
            self.assertEqual(set(pages), {"p0", "p1", "p2"})
            self.assertTrue(all(len(r) == 9 for p in pages.values() for r in p), code)
            self.assertEqual(button_col(code), 8, code)
            self.assertEqual([page_label(code, p) for p in ("p0", "p1", "p2")], ["ABC", "abc", "123 / !?"])
        self.assertEqual(name_keys("Red1!", "BPRE"),
                         [[("p0", 2, 5)], [("p1", 0, 4)], [("p1", 0, 3)], [("p2", 0, 1)], [("p2", 2, 0)]])
        with self.assertRaises(ValueError):
            name_keys("漢", "BPRE")
        with self.assertRaises(ValueError):
            name_keys("ABCDEFGH", "BPRE")                     # 8 > 7 characters

    def test_game_config(self):
        for code in ("BPRE", "BPGE"):
            self.assertEqual(GAMES[code]["rival_name"], 0x3A4C)
            self.assertTrue(GAMES[code]["task_rival_list"])
            self.assertTrue(GAMES[code]["final_auto"])        # last line closes by itself (US)
        self.assertIsNone(GAMES["BPEE"]["task_rival_list"])
        for code in ("AXVE", "AXPE"):
            self.assertTrue(GAMES[code]["rs"])
            self.assertEqual(GAMES[code]["sb2_addr"], 0x02024EA4)
        self.assertNotEqual(GAMES["AXVE"]["cb2_overworld"], GAMES["AXPE"]["cb2_overworld"])
        for code in US:
            self.assertTrue(GAMES[code]["kbd_x"] and GAMES[code]["kbd_y"], code)

    def test_sid_is_high_half_after_n_advances(self):
        s0 = 0x12345678
        s = s0
        for _ in range(100):
            s = lc_next(s)
        t = s0
        for _ in range(100):
            t = (t * 0x41C64E6D + 0x6073) & 0xFFFFFFFF
        self.assertEqual(s, t)


if __name__ == "__main__":
    unittest.main()
