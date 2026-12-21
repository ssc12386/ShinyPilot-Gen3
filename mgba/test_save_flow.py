"""Windows regression checks. Run with python -B -m unittest mgba.test_save_flow."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mgba.pack import adapt

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'jp'))
import save_export
from mgba import save_ui


class SaveFlow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.flow = SimpleNamespace(root=None, warn=Mock())
        self.flow.app = SimpleNamespace(any_running=lambda: False)

    def test_stale_session_alone_cannot_block_import(self):
        with patch.object(save_ui, '_owned_games', return_value=('player', {})), \
             patch.object(save_ui, '_choose_game_action') as prompt:
            self.assertTrue(save_ui._confirm_game_change(self.flow))
            prompt.assert_not_called()

    def test_minimized_game_requires_explicit_close(self):
        live = ('player', {42: 123})
        with patch.object(save_ui, 'SESSION', str(self.root / 'missing.json')), \
             patch.object(save_ui, '_owned_games', return_value=live), \
             patch.object(save_ui, '_choose_game_action', side_effect=['cancel', 'restore', 'close']), \
             patch.object(save_ui, '_show_game') as restore, \
             patch.object(save_ui, 'close_for_relaunch') as close:
            self.assertFalse(save_ui._confirm_game_change(self.flow))
            restore.assert_not_called()
            self.assertFalse(save_ui._confirm_game_change(self.flow))
            restore.assert_called_once_with(123)
            close.assert_not_called()
            self.assertTrue(save_ui._confirm_game_change(self.flow))
            close.assert_called_once_with(42, 'player')

    def test_never_close_replacement_window(self):
        with patch.object(save_ui, 'SESSION', str(self.root / 'missing.json')), \
             patch.object(save_ui, '_owned_games', side_effect=[('a', {1: 2}), ('a', {3: 4})]), \
             patch.object(save_ui, '_choose_game_action', return_value='close'), \
             patch.object(save_ui, 'close_for_relaunch') as close:
            self.assertFalse(save_ui._confirm_game_change(self.flow))
            close.assert_not_called()

    def test_both_editions_use_same_player_and_preserve_rtc(self):
        for region in ('jp', 'us'):
            def stage(file):
                name = region + '/' + file
                return adapt(name, (BASE / name).read_text(encoding='utf-8-sig'))
            main = stage('main.py')
            self.assertEqual(main.count('resume_game(a.rom, launch)'), 3)
            launcher = stage('emulator/launcher.py')
            self.assertIn('entry.name.lower() in names', launcher)
            self.assertNotIn('exe = short_path(self.exe)', launcher)
            env = {'__name__': 'import_test'}
            exec(stage('automation/manual_session.py'), env)
            work = self.root / region
            work.mkdir()
            env.update(ROOT=str(work), SESSION=str(work / 'session.json'),
                       read_save=lambda _: {'engine': 'rse'})
            source = work / 'input.sav'
            raw = bytes(131072) + bytes(range(16))
            source.write_bytes(raw)
            env['import_save'](str(source), str(work / 'test.gba'), 'BPEJ')
            normalized = work / 'test.sav'
            self.assertEqual(normalized.read_bytes(), raw[:-16])
            self.assertEqual(save_export._imported_bytes(normalized), raw)
            self.assertEqual(source.read_bytes(), raw)

    def test_cancel_and_collision_leave_original_untouched(self):
        existing = self.root / '原版.sav'
        existing.write_bytes(b'old')
        with patch.object(save_export.filedialog, 'asksaveasfilename', side_effect=[str(existing), '']):
            self.assertIsNone(save_export._choose_copy(self.flow, b'new', 'game.sav', 'Export'))
        self.flow.warn.assert_called_once()
        self.assertEqual(existing.read_bytes(), b'old')

    def test_changed_during_picker_cannot_export_stale_bytes(self):
        battery = self.root / 'input.sav'
        dest = self.root / '导出.sav'
        battery.write_bytes(b'new')
        with patch.object(save_export.filedialog, 'asksaveasfilename', return_value=str(dest)):
            with self.assertRaises(ValueError):
                save_export._choose_copy(self.flow, b'old', 'game.sav', 'Export', battery)
            self.assertFalse(dest.exists())
            save_export._choose_copy(self.flow, b'new', 'game.sav', 'Export', battery)
        self.assertEqual(dest.read_bytes(), b'new')
