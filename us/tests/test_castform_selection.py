"""Static capture must not execute a gift before the user chooses a row."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from automation import static_hunt as hunt
from automation import manual_session


class EmeraldScene(unittest.TestCase):
    def setUp(self):
        from automation.tid_sid import GAMES
        self.r = Mock(code="BPEE")
        self.r.u32.return_value = GAMES["BPEE"]["cb2_overworld"]
        self.r.sb.return_value = 0
        self.r.c.read.return_value = bytes((32, 1))
        self.r.flag.return_value = False
        self.r.var.return_value = 1
        self.r.party_count.return_value = 5
        self.player = dict(map=(32, 1), x=4, y=6)

    def test_story_variable_before_flag(self):
        self.assertTrue(hunt.StaticRunner.castform_scene(self.r, self.player))
        self.assertIs(hunt.StaticRunner.check_castform_scene(self.r), False)
        self.r.c.press.assert_not_called()

    def test_claimed_or_full(self):
        self.r.flag.side_effect = lambda n: n == 0x97
        self.assertFalse(hunt.StaticRunner.castform_scene(self.r, self.player))
        with self.assertRaises(RuntimeError):
            hunt.StaticRunner.check_castform_scene(self.r)
        self.r.flag.side_effect = None
        self.r.party_count.return_value = 6
        with self.assertRaises(RuntimeError):
            hunt.StaticRunner.check_castform_scene(self.r)

    def test_wrong_floor_or_before_battle(self):
        self.r.c.read.return_value = bytes((32, 0))
        with self.assertRaises(RuntimeError):
            hunt.StaticRunner.check_castform_scene(self.r)
        self.r.c.read.return_value = bytes((32, 1))
        self.r.var.return_value = 0
        self.assertFalse(hunt.StaticRunner.castform_scene(self.r, self.player))
        with self.assertRaises(RuntimeError):
            hunt.StaticRunner.check_castform_scene(self.r)


class CastformSelection(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(rom="emerald_us.gba", target="castform", manual_open=False, reset_seed=False, target_row=None, ability_id=None,
                                    capture_current=True, prize=None, max_wait=500, limit=0,
                                    target_wait=None, keep_open=False, release_on_shiny=False,
                                    no_pause=False, ready_id="test", target_snapshot="{}")
        self.criteria = SimpleNamespace(shiny=False)
        self.vba = Mock()
        self.bridge = Mock()
        self.runner = Mock()
        cfg = dict(target="castform", species=385, level=25, tid=1, sid=2, pos=[4, 6],
                   calibration={"offset": 3}, per_frame="1", ready_id="test")
        self.runner.cfg = cfg
        self.runner.rom.name.return_value = "Castform"
        self.runner.check_castform_scene.return_value = False
        self.runner.targets.return_value = [(w, 0, SimpleNamespace(species=385, pid=2)) for w in (20, 80)]
        self.runner.row.side_effect = lambda w, *args: {"wait": w}
        self.messages = []
        for obj, attr, value in [
            (main.abilities, "pair", Mock(return_value=(59, 59))),
            (hunt, "say", self.messages.append), (hunt, "load_cfg", Mock(return_value=cfg)),
            (hunt, "snapshot", Mock(return_value={"ready_id": "test"})),
            (hunt, "StaticRunner", Mock(return_value=self.runner)),
            (manual_session, "record_ready_session", Mock()),
            (manual_session, "capture_current", Mock(side_effect=self.capture)),
            (main, "launch", Mock(return_value=(self.vba, self.bridge))),
        ]:
            p = patch.object(obj, attr, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in [("emulator.controller.acquire_run_lock", True),
                            ("rng.rom_data.RomData", SimpleNamespace(code="BPEE"))]:
            p = patch(name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def capture(self, *args, **kw):
        self.assertIs(kw["close_menus"](self.bridge), False)
        return self.bridge

    def test_capture_filter_and_select_second(self):
        main.run_static(self.args, self.criteria)
        self.assertFalse(self.criteria.shiny)
        self.runner.check_castform_scene.assert_called_once()
        self.runner.refresh.assert_called_once_with(None, 500, expect="castform")
        self.bridge.chain.assert_called_once_with("LOAD %d" % hunt.SLOT_READY, "QUIT")
        rows = [json.loads(s[4:]) for s in self.messages if s.startswith("ROW\t")]
        self.assertEqual([r["wait"] for r in rows], [20, 80])
        self.args.capture_current = False
        self.criteria.shiny = True
        main.run_static(self.args, self.criteria)
        self.runner.execute.assert_not_called()
        self.assertEqual(self.runner.refresh.call_count, 1)
        self.args.target_wait = rows[1]["wait"]
        self.args.target_snapshot = json.dumps({"ready_id": "test"})
        main.run_static(self.args, self.criteria)
        self.runner.execute.assert_called_once_with(80, release_on_shiny=False, pause_on_success=True,
                                                    stop_bridge=self.vba.stop_hunt_bridge)

    def test_no_matches_restores_dialogue(self):
        self.runner.targets.return_value = []
        main.run_static(self.args, self.criteria)
        self.runner.execute.assert_not_called()
        self.bridge.chain.assert_called_once_with("LOAD %d" % hunt.SLOT_READY, "QUIT")

    def test_stale_row_never_launches(self):
        self.args.capture_current = False
        self.args.target_wait = 80
        self.args.target_snapshot = json.dumps({"ready_id": "old"})
        with self.assertRaises(SystemExit):
            main.run_static(self.args, self.criteria)
        main.launch.assert_not_called()
