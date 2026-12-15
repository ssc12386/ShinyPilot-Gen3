"""Offline checks for the 表里ID刷取 helpers (values observed in VBA-RR)."""
import unittest

from automation.tid_sid import (CHARCODE, decode_name, encode_name, keyboard_pages, lc_next, name_keys)


class TidSidTests(unittest.TestCase):
    def test_charcodes_seen_in_game(self):
        # stored names read from SaveBlock2 after the naming screen
        self.assertEqual(CHARCODE["あ"], 0x01)
        self.assertEqual(CHARCODE["カ"], 0x56)
        self.assertEqual(CHARCODE["ガ"], 0x87)
        self.assertEqual(CHARCODE["バ"], 0x96)
        self.assertEqual(CHARCODE["パ"], 0x9B)
        self.assertEqual(CHARCODE["が"], 0x37)
        self.assertEqual(encode_name("レッド")[:4], bytes([0x7A, 0xA0, 0x95, 0xFF]))
        self.assertEqual(decode_name(bytes.fromhex("7aa095ffffff0000")), "レッド")

    def test_keyboard_cells(self):
        pages = keyboard_pages("BPRJ")
        self.assertTrue(all(len(r) == 20 for p in pages.values() for r in p))
        # ゛ at (16,1), ゜ at (17,1); column 15 of row 1 is a space
        self.assertEqual(name_keys("ガ"), [[("kata", 1, 0)], [("kata", 1, 16)]])
        self.assertEqual(name_keys("ぱ"), [[("hira", 1, 6)], [("hira", 1, 17)]])
        self.assertEqual(name_keys("レッド"), [[("kata", 3, 9)], [("kata", 2, 15)], [("kata", 3, 4)], [("kata", 1, 16)]])
        # ABC page: letters, digits, symbols (codes measured in the game)
        self.assertEqual(name_keys("Az9"), [[("abc", 0, 0)], [("abc", 3, 6)], [("abc", 1, 17)]])
        self.assertEqual(encode_name("Red1")[:5], bytes([0xCC, 0xD9, 0xD8, 0xA2, 0xFF]))
        self.assertIn(("hira", 0, 15), name_keys("！")[0])     # on both kana pages
        with self.assertRaises(ValueError):
            name_keys("漢")
        with self.assertRaises(ValueError):
            name_keys("あいうえおか")

    def test_rival_name_config(self):
        from automation.tid_sid import GAMES
        for code in ("BPRJ", "BPGJ"):
            self.assertEqual(GAMES[code]["rival_name"], 0x3A4C)
            self.assertTrue(GAMES[code]["task_rival_list"])
        self.assertIsNone(GAMES["BPEJ"]["task_rival_list"])

    def test_ruby_sapphire_config(self):
        from automation.tid_sid import GAMES, keyboard_pages
        for code in ("AXVJ", "AXPJ"):
            g = GAMES[code]
            self.assertTrue(g["rs"])
            self.assertEqual(g["sb2_addr"], 0x02024C04)
            self.assertIsNone(g["task_rival_list"])
            self.assertEqual(g["kbd_pages"][0], "kata")
            self.assertEqual(keyboard_pages(code), keyboard_pages("BPRJ"))
        self.assertNotEqual(GAMES["AXVJ"]["cb2_overworld"], GAMES["AXPJ"]["cb2_overworld"])

    def test_sid_is_high_half_after_n_advances(self):
        # SID = high 16 bits of the RNG after n advances from the state on the
        # professor's last line; check the stepping used by search_sid.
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
