"""Emerald Sweet Scent skipped-generation regression tests."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from automation import sweet_scent as ss
from rng.emerald_rng import advance


class TestScentRetime(TestCase):
    def setUp(self):
        r = self.r = ss.SweetScentRunner.__new__(ss.SweetScentRunner)
        r.cfg = {'calibration': {'offset': 257, 'offset_shifts': [258]}, 'enemy_party': '02024744'}
        r.rom = SimpleNamespace(code='BPEE', map_name=lambda g, n: 'Mt. Pyre')
        r.tid, r.sid = 21414, 19477
        r.c, r.log = Mock(), Mock()
        r._cp_index = lambda: {}
        r.party = lambda: [None, None, {'moves': [230], 'is_egg': False}]
        r.c.call.return_value = {'seed': 'BA132005', 'frame': '0'}
        self.ready, self.frame, self.pid = 0xBA132005, 34894, 0x247D3BC9
        self.seed = advance(self.ready, self.frame + 257)
        r._scent_menu = Mock(return_value=(b'cursor', self.ready))
        mute = patch.object(ss, 'say')
        mute.start()
        self.addCleanup(mute.stop)

    def retry(self, frame=1000):
        return list(self.r._reopen_scent(self.ready, frame, self.seed, [257, 258]))


    def test_unknown_old_offset_cannot_interrupt_retiming(self):
        self.prepare_hunt()
        self.r.cfg["calibration"]["offset_shifts"] = [None, 258]
        self.assertTrue(self.hunt()["success"])

    def test_same_seed_after_moving_never_reuses_other_state(self):
        import tempfile
        import os
        self.r.save_path = "emerald.sav"
        self.r.c.chain.return_value = [{}, {"seed": f"{self.ready:08X}"}]
        clean = [advance(self.ready, i) for i in range(601)]
        changed = clean[:]
        changed[320] = changed[321]
        def trace(n, path):
            data = clean if "_first." in path else changed
            self.r._write_trace(path, ss.struct.pack("<601I", *data))
            return data
        self.r._trace = Mock(side_effect=trace)
        with tempfile.TemporaryDirectory() as folder, patch.object(ss, "ROOT", folder), \
                patch("automation.target_status.snapshot", side_effect=[
                    {"state":"first"}, {"state":"second"}, {"state":"second"}]):
            os.mkdir(os.path.join(folder, "work"))
            self.assertIsNone(self.r.schedule(600))
            self.assertEqual(self.r.schedule(600), changed)
            self.assertEqual(self.r.schedule(600), changed)
            self.assertEqual(self.r._trace.call_count, 2)

    def test_truncated_trace_is_rejected(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "trace.bin")
            file.write_bytes(b"truncated")
            with self.assertRaises(RuntimeError):
                self.r._read_trace(file, 600)

    def test_stale_ready_is_ignored(self):
        self.r.c.call.return_value['seed'] = '00000000'
        self.assertEqual(self.retry(), [])
        self.r.c.chain.assert_not_called()

    def test_no_long_replay_without_checkpoint(self):
        self.assertEqual(self.retry(812144), [])
        self.r.c.chain.assert_not_called()

    def test_mismatched_menu_never_confirms_a_move(self):
        self.r._scent_menu.side_effect = [(b'original', 0)] + [(b'wrong', 0)] * 5
        self.assertEqual(self.retry(), [])
        self.assertEqual(self.r._scent_menu.call_count, 6)
        self.assertNotIn('PRESSAT', str(self.r.c.chain.mock_calls))

    def test_short_wait_does_not_overrun(self):
        self.assertEqual(self.retry(220), [])
        self.assertNotIn('PRESSAT', str(self.r.c.chain.mock_calls))

    def prepare_hunt(self):
        r = self.r
        r._load_overworld_for_map = lambda: True
        r.location = lambda: (24, 22, 35, 23)
        r.table_at = lambda *args: ('land', [])
        r.lead = lambda: None
        r._describe = r._describe_mon = lambda *args: 'Shuppet'
        actual = dict(pid=self.pid, species=377, level=25, tid=r.tid, sid=r.sid,
                      ivs=dict(hp=13, atk=8, **{'def':30}, spa=20, spd=31, spe=22))
        target = SimpleNamespace(pid=self.pid, species=377, level=25, ivs=actual['ivs'],
                                 interrupt_at=45, variants=[])
        target.variants = [target]
        r.candidates = lambda *args: (self.ready, [(self.frame, advance(self.seed, -257), target)])
        def result(press, delta, mon):
            return dict(press_seed=press, mon=mon, frames_to_encounter=254,
                        trace=[advance(press, delta-1), advance(press, delta+33)])
        def initial(press_seed, **kwargs):
            # First and previous button frames straddle the desired generation.
            off = 258 if kwargs['target_frame'] == self.frame else 257
            return result(press_seed, off, dict(actual, pid=0xE1CE9556, level=29))
        r.trial = Mock(side_effect=initial)
        r._reopen_scent = Mock(return_value=[
            (1, 34891, result(advance(self.seed, -257), 257, dict(actual, level=26))),
            (1, 34890, result(advance(self.seed, -258), 258, actual))])
        return actual

    def hunt(self):
        with patch.object(ss, 'locate_generation', return_value=None):
            return self.r.hunt(SimpleNamespace(problems=lambda slots: []), attempts=1, pause_on_success=False)

    def test_preserve_requested_level_and_identity(self):
        self.prepare_hunt()
        rec = self.hunt()
        self.assertEqual(self.r.trial.call_count, 4)
        self.assertEqual(self.r._reopen_scent.call_args[0][:3], (self.ready, self.frame, self.seed))
        self.assertEqual((rec['selected_wait'], rec['wait']), (34894, 34890))
        self.assertEqual((rec['actual_pid'], rec['actual_level']), ('247D3BC9', 25))
        self.r.c.call.assert_called_once_with('SAVE', ss.SLOT_SUCCESS)

    def test_no_retry_after_first_hit(self):
        actual = self.prepare_hunt()
        self.r.trial.side_effect = None
        self.r.trial.return_value = dict(press_seed=advance(self.seed, -257), mon=actual,
                                         frames_to_encounter=254, trace=[])
        self.assertTrue(self.hunt()['success'])
        self.r._reopen_scent.assert_not_called()

    def test_other_games_keep_normal_path(self):
        self.prepare_hunt()
        self.r.rom.code = 'AXVE'
        self.assertIsNone(self.hunt())
        self.r._reopen_scent.assert_not_called()

    def test_irregular_schedule_is_not_treated_as_linear(self):
        self.prepare_hunt()
        self.r._sched = []
        self.assertIsNone(self.hunt())
        self.r._reopen_scent.assert_not_called()
