"""Surfing Sweet Scent: water slot odds, water tables and water tiles (ROM data)."""
import os
import unittest

from rng.encounter_predictor import generate_wild, water_slot, land_slot

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class WaterTests(unittest.TestCase):
    def test_slot_odds(self):
        # ChooseWildMonIndex_WaterRock: 60 / 30 / 5 / 4 / 1 %
        counts = [0] * 5
        for v in range(100):
            counts[water_slot(v)] += 1
        self.assertEqual(counts, [60, 30, 5, 4, 1])
        self.assertEqual(land_slot(59), 3)

    def test_generate_uses_water_odds_for_5_slots(self):
        water = [(72, 5, 10, 127), (72, 10, 20, 127), (72, 20, 30, 127), (72, 30, 35, 127), (72, 35, 40, 127)]
        for seed in range(0, 2000, 37):
            r = generate_wild(seed, slots=water)
            self.assertTrue(0 <= r.slot < 5)
            lo, hi = water[r.slot][1:3]
            self.assertTrue(lo <= r.level <= hi)

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, "work", "firered_jp.gba")), "needs the ROM")
    def test_rom_water_table_and_tiles(self):
        from rng.rom_data import RomData
        from automation.navigator import MapData, find_map_groups, tile_kind
        rom = RomData(os.path.join(ROOT, "work", "firered_jp.gba"))
        table = rom.water_table(3, 37)                       # 19ばんすいどう
        self.assertEqual(len(table), 5)
        self.assertEqual(table[0][:3], (72, 5, 10))           # Tentacool Lv5-10, seen live 8/8
        m = MapData(rom.rom, find_map_groups(rom.rom), frlg=True)
        self.assertEqual(tile_kind(m, 3, 37, 11, 35), "water")
        self.assertEqual(tile_kind(m, 1, 95, 1, 3), "land")   # Power Plant floor


if __name__ == "__main__":
    unittest.main()
