"""Regression for resetting at Birch's bag after walking north from Littleroot."""
import struct
import unittest
from unittest.mock import Mock

from automation.static_hunt import StaticRunner
from automation.tid_sid import GAMES
from static_reseed import position


class ReseedPositionTests(unittest.TestCase):
    def setUp(self):
        self.old = dict(map=[0, 16], pos=[7, 15], tid=33333, sid=9114, target="hoenn_starter")
        r = self.r = object.__new__(StaticRunner)
        r.ram = {"sb1": 4096, "sb2": 8192}
        r.code = "AXVJ"
        r.u32 = Mock(return_value=GAMES[r.code]["cb2_overworld"])
        r.c = Mock()
        self.location = bytes((0, 16))
        self.ids = (33333, 9114)

        def read(addr, size):
            if (addr, size) == (4100, 2):
                return self.location
            if (addr, size) == (8202, 4):
                return struct.pack("<HH", *self.ids)
            self.fail((addr, size))

        r.c.read.side_effect = read
        self.player = dict(local=255, map=(0, 9), x=7, y=15, facing=2)
        self.bag = dict(local=3, map=(0, 16), x=7, y=14)
        r.objects = lambda: [self.player.copy(), self.bag.copy()]

    def test_stale_spawn_map_is_ignored(self):
        position(self.r, self.old, 2)
        self.r.c.inputs.assert_not_called()

    def test_wrong_live_map_is_rejected_even_if_object_matches(self):
        self.player["map"] = (0, 16)
        self.location = bytes((0, 9))
        with self.assertRaises(RuntimeError):
            position(self.r, self.old, 2)

    def test_wrong_ids_are_rejected(self):
        for self.ids in ((33333, 9115), (33334, 9114)):
            with self.assertRaises(RuntimeError):
                position(self.r, self.old, 2)

    def test_wrong_tile_is_rejected(self):
        self.player["x"] += 1
        with self.assertRaises(RuntimeError):
            position(self.r, self.old, 2)

    def test_wrong_target_is_rejected(self):
        self.old["target"] = "castform"
        with self.assertRaises(RuntimeError):
            position(self.r, self.old, 2)


if __name__ == "__main__":
    unittest.main()
