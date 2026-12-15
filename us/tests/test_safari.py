"""Regression coverage for Safari mode in the JP and US encounter engines."""
import unittest
from unittest.mock import patch
import struct
from types import SimpleNamespace

from rng.emerald_rng import LCRNG, advance
from rng.encounter_predictor import generate_wild
from rng import sweet_scent_model as model
from rng.lead import Lead, from_cfg, to_cfg, SYNCHRONIZE, CUTE_CHARM, STATIC
from automation.sweet_scent import SweetScentRunner, md

TABLE = [(s, level, level, 127) for s, level in
         [(43,25),(43,27),(203,25),(203,27),(177,25),(84,25),
          (44,25),(202,27),(25,25),(202,27),(25,27),(202,29)]]
SAFARI = Lead(0, 0, "-", safari=True)


class SafariTest(unittest.TestCase):
    def test_emerald_live_pikachu(self):
        # BPEE, Safari 26-3. A one-call calibration shift gives the same
        # PID and IVs, but a different encounter. Preserve the real slot.
        mon = dict(species=25, level=25, pid=0x4C546D9F, tid=21414, sid=19477,
                   ivs=dict(hp=15, atk=2, **{'def':8}, spe=20, spa=22, spd=29))
        seed = 0x4097D09F
        good = model.predict(seed, 21414, 19477, TABLE, lead=SAFARI)
        old = model.predict(advance(seed,1), 21414, 19477, TABLE)
        self.assertTrue(model.matches_actual(old, mon['pid'], mon['ivs']))
        self.assertFalse(model.matches_encounter(old, mon, 21414, 19477))
        self.assertTrue(model.matches_encounter(good, mon, 21414, 19477))

    def test_call_order_and_roundtrip(self):
        for ab in (0, SYNCHRONIZE, CUTE_CHARM, STATIC):
            lead=Lead(ab, 7, 'F', (1,5) if ab==STATIC else None, safari=True)
            self.assertEqual(lead, from_cfg(to_cfg(lead)))
            for seed in range(0, 4096, 67):
                rng=LCRNG(seed)
                rng.next16()
                if ab==STATIC: rng.next16()
                rng.next16()
                if ab==CUTE_CHARM: rng.next16()
                rng.next16()
                nature=7 if ab==SYNCHRONIZE and rng.next16()%2==0 else rng.next16()%25
                p=generate_wild(seed, slots=TABLE, lead=lead)
                self.assertEqual(p.nature,nature)
        old=dict(ability=28,nature=7,gender='M',typed=None)
        self.assertEqual(to_cfg(from_cfg(old)),old)
        self.assertFalse(from_cfg(old).safari)
        self.assertIsNone(from_cfg(None))

    def test_mode_and_feeders(self):
        for code, offset, mask, feeder in [
            ('BPEJ',0x1381,16,0x02039D20), ('BPEE',0x1381,16,0x0203A054),
            ('AXVJ',0x1325,16,0x02038508), ('AXPE',0x1325,16,0x0203880C),
            ('BPRJ',0xfe0,1,None), ('BPGE',0xfe0,1,None)]:
            r=SweetScentRunner.__new__(SweetScentRunner)
            r.rom=SimpleNamespace(code=code)
            r.party=lambda: []
            r.cfg={}
            ram={offset:b'\0',0:struct.pack('<hhbb',32,10,26,3),feeder:bytes(160)}
            r.c=SimpleNamespace(read=lambda addr,n:ram[addr][:n])
            with patch.object(md,'save_block_address',return_value=0):
                self.assertIsNone(r.lead_at('land',26,3))
                ram[offset]=bytes([mask])
                self.assertTrue(r.safari_mode())
                for area in ['land','water','fish']:
                    self.assertEqual(r.lead_at(area,26,3),SAFARI if feeder else None)
                if feeder:
                    ram[feeder]=struct.pack('<hhbB10x',45,17,3,42)+bytes(144)
                    self.assertEqual(r.lead_at('fish',26,3),SAFARI)
                    ram[feeder]=struct.pack('<hhbB10x',44,17,3,42)+bytes(144)
                    with self.assertRaises(RuntimeError): r.lead_at('land',26,3)
                    self.assertEqual(r.lead_at('water',26,2),SAFARI)
