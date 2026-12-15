import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from automation import manual_session as manual


class TestSaveImport(unittest.TestCase):
    def test_zero_limit_lists_all_candidates(self):
        from rng.sweet_scent_model import search_press_seeds
        from rng.shiny_search import Criteria
        args=(0,2,200,Criteria(),123,456)
        all_rows=search_press_seeds(*args,limit=0)
        self.assertGreater(len(all_rows),50)
        self.assertEqual(all_rows,search_press_seeds(*args,limit=2000))
        self.assertEqual(len(search_press_seeds(*args,limit=3)),3)
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root/'work').mkdir()
        self.states = self.root/'emulator/vba-rr/save'
        self.states.mkdir(parents=True)
        self.rom = self.root/'work/sapphire_jp.gba'
        self.save = self.rom.with_suffix('.sav')
        self.save.write_bytes(b'old save')
        self.state = self.states/'sapphire_jp2.sgm'
        self.state.write_bytes(b'old ready')
        self.source = self.root/'import.sav'
        self.source.write_bytes(b'new save')
        self.session = self.root/'work/manual_session.json'
        self.session.write_text('{}')
        self.patches = [patch.object(manual,'ROOT',str(self.root)),
                        patch.object(manual,'SESSION',str(self.session)),
                        patch.object(manual,'read_save',return_value={'engine':'rse'})]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.temp.cleanup()

    def test_import_preserves_source_and_backs_up_previous_data(self):
        _, backup = manual.import_save(str(self.source),str(self.rom),'AXPJ')
        self.assertEqual(self.source.read_bytes(), b'new save')
        self.assertEqual(self.save.read_bytes(), b'new save')
        self.assertEqual((Path(backup)/self.save.name).read_bytes(), b'old save')
        self.assertEqual((Path(backup)/self.state.name).read_bytes(), b'old ready')
        self.assertFalse(self.state.exists())
        self.assertFalse(self.session.exists())

    def test_reimport_same_file_is_supported(self):
        manual.import_save(str(self.save),str(self.rom),'AXPJ')
        self.assertEqual(self.save.read_bytes(), b'old save')

    def test_ready_session_rebuilt_when_metadata_is_missing(self):
        self.session.unlink()
        result = manual.record_ready_session(str(self.rom), 'AXPJ', 12345)
        self.assertTrue(self.session.exists())
        self.assertEqual(result['pid'], 12345)
        self.assertEqual(result['phase'], 'ready')
        self.assertEqual(result['save_hash'], manual.file_hash(str(self.save)))

    def test_ready_session_replaces_stale_metadata(self):
        self.session.write_text('invalid old metadata')
        result = manual.record_ready_session(str(self.rom), 'AXPJ', 23456)
        self.assertEqual(result['pid'],23456)
        self.assertEqual(result['code'],'AXPJ')

    def test_wrong_game_does_not_change_existing_data(self):
        with self.assertRaises(ValueError):
            manual.import_save(str(self.source),str(self.rom),'BPRJ')
        self.assertEqual(self.save.read_bytes(),b'old save')
        self.assertTrue(self.state.exists())
        self.assertTrue(self.session.exists())

    def test_invalid_save_does_not_change_existing_data(self):
        with patch.object(manual,'read_save',side_effect=ValueError('bad save')):
            with self.assertRaises(ValueError):
                manual.import_save(str(self.source),str(self.rom),'AXPJ')
        self.assertEqual(self.save.read_bytes(),b'old save')
        self.assertTrue(self.state.exists())

    def test_failed_capture_cannot_be_searched_as_ready(self):
        manual.save_session({'code':'BPRJ','phase':'manual'})
        with self.assertRaises(RuntimeError):
            manual.check_legacy_ready('BPRJ')
        manual.check_legacy_ready('AXPJ')
        manual.save_session({'code':'BPRJ','phase':'captured'})
        manual.check_legacy_ready('BPRJ')
