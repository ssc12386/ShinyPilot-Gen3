import os
import struct
import tempfile
import unittest
import hashlib
from emulator.memory_discovery import static_save_blocks, save_block_address
from automation.sweet_scent import SweetScentRunner
from rng.sweet_scent_model import profile_for, predict, matches_encounter
from rng.pokemon import fmt_ivs


class TestRS(unittest.TestCase):
    def test_fixed_blocks_and_ambiguity(self):
        raw = bytearray(0xE000)
        for i in range(14):
            struct.pack_into('<HHII', raw, i * 0x1000 + 0xFF4, i, 0, 0x08012025, 1)
        raw[:14] = bytes(range(1, 15))
        raw[0x1000:0x100E] = bytes(range(20, 34))
        struct.pack_into('<I', raw, 0x1234, 1)
        raw[0x1238:0x1288] = bytes(range(50, 130))
        ram = bytearray(0x40000)
        ram[0x8000:0x800E] = raw[:14]
        ram[0x10000:0x10300] = raw[0x1000:0x1300]
        iw = bytearray(0x8000)
        iw[0x2000:0x2050] = raw[0x1238:0x1288]

        class Controller:
            def dump(self, *args):
                return bytes(iw if args[0] == 0x03000000 else ram)
            def read(self, address, count):
                return bytes(ram[address - 0x02000000:address - 0x02000000 + count])

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'test.sav')
            with open(path, 'wb') as f:
                f.write(raw)
            c = Controller()
            cfg = static_save_blocks(c, path)
            self.assertEqual(cfg, {'sb1_addr': '02010000', 'sb2_addr': '02008000', 'player_party': '03002000'})
            self.assertEqual(save_block_address(c, cfg, 1), 0x02010000)
            # A continue-warp clears this byte without changing identity.
            ram[0x8009] = 0
            self.assertEqual(static_save_blocks(c, path), cfg)
            ram[0x9000:0x900E] = raw[:14]
            with self.assertRaises(RuntimeError):
                static_save_blocks(c, path)

    def test_calibration_gate(self):
        runner = SweetScentRunner.__new__(SweetScentRunner)
        runner.cfg = {}
        with self.assertRaises(RuntimeError):
            runner.validate_rs_calibration()
        rows = [{'model_ok': True, 'species_ok': True} for _ in range(8)]
        runner.cfg = {'calibration': {'trials': rows}}
        runner.validate_rs_calibration()
        rows[-1]['species_ok'] = False
        with self.assertRaises(RuntimeError):
            runner.validate_rs_calibration()

    def test_profiles_have_conservative_iv_variants(self):
        for code in ('AXVJ', 'AXPJ'):
            p = predict(0, 123, 456, profile=profile_for(code))
            self.assertGreaterEqual(len(p.variants), 3)

    def test_live_rs_shinies(self):
        for code, seed, pid, ivs in [
            ('AXPJ', 0xE8DA9BEA, 0x2DB6998C, '17/13/29/14/1/26'),
            ('AXVJ', 0x0F42E882, 0xF09344AC, '6/11/25/0/26/10'),
        ]:
            p = predict(seed, 50649, 29158, profile=profile_for(code))
            self.assertTrue(p.reliable)
            self.assertTrue(p.shiny)
            self.assertEqual(p.pid, pid)
            self.assertTrue(any(fmt_ivs(v.ivs) == ivs for v in p.variants))

    def test_same_pid_with_wrong_species_is_not_success(self):
        from types import SimpleNamespace
        p = SimpleNamespace(pid=1, ivs={'hp':31}, species=43, level=14)
        m = {'pid':1, 'ivs':{'hp':31}, 'species':43, 'level':14, 'tid':7, 'sid':9}
        self.assertTrue(matches_encounter(p, m, 7, 9))
        for field in ('species', 'level', 'tid', 'sid'):
            bad = dict(m)
            bad[field] += 1
            self.assertFalse(matches_encounter(p, bad, 7, 9))


class TestRSMapIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = os.path.dirname(os.path.dirname(__file__))
        cls.rom_path = os.path.join(cls.root, 'work', 'sapphire_jp.gba')
        cls.save_path = os.path.join(cls.root, 'work', 'sapphire_jp.sav')
        if not os.path.exists(cls.rom_path) or not os.path.exists(cls.save_path):
            raise unittest.SkipTest('Local Sapphire ROM/save required')

    def test_mirage_layout_and_test_save(self):
        from rng.rom_data import RomData
        from automation.navigator import MapData, find_map_groups, has_grass
        from tools.save_teleport import teleport_copy, pick_grass_tile, _latest_slot, _checksum, _size_for
        from automation.save_info import read_save, hunt_map
        r = RomData(self.rom_path)
        m = MapData(r.rom, find_map_groups(r.rom), frlg=False)
        self.assertFalse(has_grass(m, 0, 45))
        m.set_layout_id(0, 45, 46)
        self.assertTrue(has_grass(m, 0, 45))
        tile = pick_grass_tile(m, 0, 45)
        with open(self.save_path, 'rb') as f:
            original = f.read()
        with tempfile.TemporaryDirectory() as directory:
            target = os.path.join(directory, 'mirage.sav')
            teleport_copy(self.save_path, target, 0, 45, *tile, mirage=True)
            info = read_save(target)
            self.assertEqual(info['map'], (0, 45))
            self.assertEqual(info['pos'], tile)
            self.assertEqual(hunt_map(r, info), (0, 45, '当前地图'))
            with open(target, 'rb') as f:
                modified = f.read()
            for sid, off in _latest_slot(modified).items():
                sec = modified[off:off+4096]
                self.assertEqual(_checksum(sec, _size_for(sec)), struct.unpack_from('<H', sec, 0xFF6)[0])
        with open(self.save_path, 'rb') as f:
            self.assertEqual(hashlib.sha256(f.read()).digest(), hashlib.sha256(original).digest())

    def test_recorded_route_survey(self):
        import json
        from rng.rom_data import RomData
        from rng.emerald_rng import advance
        for game, code in [('sapphire', 'AXPJ'), ('ruby', 'AXVJ')]:
            path = os.path.join(self.root, 'logs', 'route_survey_%s.json' % game)
            if not os.path.exists(path):
                self.skipTest('Full route survey logs required')
            with open(path, encoding='utf-8') as f:
                report = json.load(f)
            rom = RomData(os.path.join(self.root, 'work', game + '_jp.gba'))
            expected = {'0-%d' % n for n in (16,17,18,19,25,26,27,28,29,30,31,32,33,34,35,36,38,45)}
            self.assertEqual(set(report['results']), expected)
            for key, result in report['results'].items():
                with self.subTest(game=game, map=key):
                    self.assertEqual(result['result'], 'ok')
                    self.assertTrue(result['predicted_hit'])
                    hit = result['hit']
                    self.assertEqual(hit['pred_species'], hit['actual_species'])
                    self.assertEqual(hit['pred_level'], hit['actual_level'])
                    self.assertEqual((hit['actual_tid'], hit['actual_sid']), (50649, 29158))
                    slots = rom.land_table(*result['map'])
                    target = predict(int(hit['gen_seed'], 16), 50649, 29158, slots, profile_for(code))
                    self.assertEqual(target.species, hit['actual_species'])
                    self.assertEqual(target.level, hit['actual_level'])
                    self.assertTrue(any('%08X' % v.pid == hit['actual_pid'] and fmt_ivs(v.ivs) == hit['actual_ivs']
                                        for v in target.variants))
                    for row in result['calibration']['trials']:
                        p = predict(advance(int(row['press_seed'],16), row['offset']),
                                    50649, 29158, slots, profile_for(code))
                        self.assertTrue(any('%08X' % v.pid == row['pid'] and fmt_ivs(v.ivs) == row['ivs']
                                            for v in p.variants))
                        self.assertEqual(p.species, row['species'])
                        self.assertEqual(p.level, row['level'])
