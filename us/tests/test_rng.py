"""Offline tests for the Gen 3 RNG core (fixed seeds, no emulator needed)."""
import os
import random
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rng.emerald_rng import next_state, prev_state, advance, distance, signed_distance, LCRNG
from rng.encounter_predictor import generate_wild_h1, generate_method1, land_slot, find_generating_seed
from rng.pokemon import is_shiny, gender_of, ivs_from_words, parse_nature
from rng.shiny_search import Criteria, search
from rng.pk3 import decode, ORDERS


def naive(seed, n):
    for _ in range(n):
        seed = (seed * 0x41C64E6D + 0x6073) & 0xFFFFFFFF
    return seed


class TestLCRNG(unittest.TestCase):
    def test_first_outputs_from_zero(self):
        r = LCRNG(0)
        outs = [r.next16() for _ in range(3)]
        # Seed 0: state1 = 0x00006073, state2 = 0xE97E7B6A, state3 = 0x52713895
        self.assertEqual(outs, [0x0000, 0xE97E, 0x5271])

    def test_prev_inverts_next(self):
        for s in (0, 1, 0xDEADBEEF, 0xFFFFFFFF):
            self.assertEqual(prev_state(next_state(s)), s)

    def test_advance_matches_naive(self):
        rnd = random.Random(1)
        for _ in range(30):
            s, n = rnd.getrandbits(32), rnd.randrange(0, 5000)
            self.assertEqual(advance(s, n), naive(s, n))
        self.assertEqual(advance(advance(0x1234, 777), -777), 0x1234)

    def test_distance(self):
        rnd = random.Random(2)
        for _ in range(50):
            s, n = rnd.getrandbits(32), rnd.getrandbits(32)
            self.assertEqual(distance(s, advance(s, n)), n)
        self.assertEqual(signed_distance(advance(5, 10), 5), -10)


class TestGeneration(unittest.TestCase):
    def test_h1_matches_manual_sequence(self):
        seed = 0x12345678
        r = LCRNG(seed)
        slot, lv, nat = r.next16(), r.next16(), r.next16() % 25
        while True:
            lo, hi = r.next16(), r.next16()
            pid = hi << 16 | lo
            if pid % 25 == nat:
                break
        iv1, iv2 = r.next16(), r.next16()
        g = generate_wild_h1(seed)
        self.assertEqual(g.pid, pid)
        self.assertEqual(g.nature, nat)
        self.assertEqual(g.slot, land_slot(slot))
        self.assertEqual(g.ivs, ivs_from_words(iv1, iv2))
        self.assertEqual(g.calls, r.calls)

    def test_method1_known(self):
        # Seed 0 Method 1: pid = E97E<<16 | 0000 ... from outputs 0x0000,0xE97E
        m = generate_method1(0)
        self.assertEqual(m["pid"], 0xE97E0000)

    def test_slots(self):
        self.assertEqual([land_slot(v) for v in (0, 19, 20, 49, 98, 99)], [0, 0, 1, 2, 10, 11])

    def test_shiny_gender(self):
        self.assertTrue(is_shiny(0xCDFDCDFD, 0, 0))   # hi == lo -> 0
        self.assertTrue(is_shiny(0x00070000, 0, 0))   # xor = 7 -> shiny
        self.assertFalse(is_shiny(0x00080000, 0, 0))  # xor = 8 -> not shiny
        self.assertEqual(gender_of(0x00000010, 127), "F")
        self.assertEqual(gender_of(0x000000FF, 127), "M")
        self.assertEqual(gender_of(0x00000000, 255), "-")
        self.assertEqual(parse_nature("固执"), 3)
        self.assertEqual(parse_nature("Adamant"), 3)

    def test_find_generating_seed(self):
        s = advance(0, 123456)
        g = generate_wild_h1(s)
        cands = [(i, advance(0, i)) for i in range(123400, 123500)]
        hits = find_generating_seed(g.pid, g.ivs, cands)
        self.assertIn(123456, [h[0] for h in hits])

    def test_search_shiny(self):
        tid, sid = 21414, 19477
        res = search(0, 0, 200000, Criteria(shiny=True), tid, sid, limit=3)
        self.assertTrue(res)
        for idx, seed, r in res:
            self.assertEqual(advance(0, idx), seed)
            self.assertTrue(is_shiny(r.pid, tid, sid))

    def test_exact_and_max_ivs(self):
        c = Criteria(min_ivs={"atk": 28, "hp": 16}, max_ivs={"atk": 28, "hp": 16})
        res = search(0, 0, 300000, c, 0, 0, limit=5)
        self.assertTrue(res)
        for _, _, r in res:
            self.assertEqual((r.ivs["atk"], r.ivs["hp"]), (28, 16))
        self.assertTrue(Criteria(min_ivs={"spe": 20}, max_ivs={"spe": 10}).problems())
        self.assertFalse(Criteria(max_ivs={"spe": 0}).problems())

    def test_criteria_problems(self):
        table = [(1, 2, 3, 255)] * 12
        self.assertTrue(Criteria(gender="F").problems(table))
        self.assertFalse(Criteria(shiny=True).problems(table))


class TestPk3(unittest.TestCase):
    def _encode(self, pid, otid, species, ivword, moves=(1, 0, 0, 0)):
        subs = {
            "G": struct.pack("<HHIBBH", species, 0, 100, 0, 0, 0),
            "A": struct.pack("<4H4B", *moves, 35, 0, 0, 0),
            "E": bytes(12),
            "M": struct.pack("<BBHII", 0, 0, 0, ivword, 0),
        }
        order = ORDERS[pid % 24]
        data = b"".join(subs[c] for c in order)
        chk = sum(struct.unpack("<24H", data)) & 0xFFFF
        key = pid ^ otid
        enc = b"".join(struct.pack("<I", struct.unpack_from("<I", data, i)[0] ^ key) for i in range(0, 48, 4))
        raw = struct.pack("<II", pid, otid) + bytes(20)
        raw = raw[:0x1C] + struct.pack("<H", chk) + b"\0\0" + enc
        raw += bytes(4) + bytes([5]) + bytes(100 - 0x55)
        return raw

    def test_roundtrip(self):
        ivword = 31 | (30 << 5) | (29 << 10) | (28 << 15) | (27 << 20) | (26 << 25)
        raw = self._encode(0xA1B2C3D4, 0x4C135396, 43, ivword)
        m = decode(raw)
        self.assertEqual(m["species"], 43)
        self.assertEqual(m["ivs"], {"hp": 31, "atk": 30, "def": 29, "spe": 28, "spa": 27, "spd": 26})
        self.assertEqual(m["level"], 5)
        bad = bytearray(raw); bad[0x30] ^= 1
        self.assertIsNone(decode(bytes(bad)))


if __name__ == "__main__":
    unittest.main()
