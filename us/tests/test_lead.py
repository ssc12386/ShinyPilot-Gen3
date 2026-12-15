"""Emerald lead abilities in wild generation (rng/lead.py), call by call."""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from rng.emerald_rng import LCRNG
from rng.encounter_predictor import generate_wild
from rng.lead import Lead, SYNCHRONIZE, CUTE_CHARM, STATIC, HUSTLE
from rng.pokemon import gender_of

# Route 110-like table: (species, min, max, ratio)
TABLE = [(286, 12, 12, 127), (337, 12, 12, 127), (309, 12, 12, 127), (337, 13, 13, 127),
         (353, 13, 13, 127), (367, 13, 13, 127), (354, 13, 13, 127), (43, 13, 13, 127),
         (309, 12, 14, 127), (43, 12, 14, 127), (337, 13, 13, 127), (337, 13, 13, 127)]


def rolls(seed, n):
    r = LCRNG(seed)
    return [r.next16() for _ in range(n)]


class TestLead(unittest.TestCase):
    def test_no_lead_unchanged(self):
        for seed in range(0, 2 ** 32, 2 ** 32 // 97):
            a = generate_wild(seed, 1, 2, TABLE)
            b = generate_wild(seed, 1, 2, TABLE, None, None)
            self.assertEqual((a.pid, a.ivs, a.calls), (b.pid, b.ivs, b.calls))

    def test_synchronize(self):
        lead = Lead(SYNCHRONIZE, 7, "M")
        synced = 0
        for seed in range(1, 2 ** 32, 2 ** 32 // 301):
            r = generate_wild(seed, 0, 0, TABLE, None, lead)
            v = rolls(seed, 3)
            if v[2] % 2 == 0:                      # slot, level, sync roll
                synced += 1
                self.assertTrue(r.synced)
                self.assertEqual(r.nature, 7)
            else:
                self.assertEqual(r.nature, rolls(seed, 4)[3] % 25)
            self.assertEqual(r.pid % 25, r.nature)
        self.assertTrue(100 < synced < 200)

    def test_cute_charm(self):
        lead = Lead(CUTE_CHARM, 0, "F")
        forced = 0
        for seed in range(1, 2 ** 32, 2 ** 32 // 301):
            r = generate_wild(seed, 0, 0, TABLE, None, lead)
            v = rolls(seed, 3)
            if v[2] % 3:
                forced += 1
                self.assertEqual(r.charm, "M")
                self.assertEqual(gender_of(r.pid, 127), "M")
        self.assertTrue(150 < forced < 250)

    def test_cute_charm_skips_single_gender(self):
        table = [(81, 5, 5, 255)] * 12                 # genderless: no Cute Charm roll
        lead = Lead(CUTE_CHARM, 0, "F")
        for seed in range(1, 2 ** 32, 2 ** 32 // 51):
            self.assertEqual(generate_wild(seed, 0, 0, table, None, lead).pid,
                             generate_wild(seed, 0, 0, table).pid)

    def test_static(self):
        typed = (1, 3, 4, 6, 10, 11)
        lead = Lead(STATIC, 0, "M", typed)
        for seed in range(1, 2 ** 32, 2 ** 32 // 301):
            r = generate_wild(seed, 0, 0, TABLE, None, lead)
            v = rolls(seed, 2)
            if v[0] % 2 == 0:
                self.assertEqual(r.slot, typed[v[1] % len(typed)])
        # all 12 entries of the type: one call, then the normal roll
        lead = Lead(STATIC, 0, "M", tuple(range(12)))
        for seed in range(1, 2 ** 32, 2 ** 32 // 51):
            r = generate_wild(seed, 0, 0, TABLE, None, lead)
            plain = generate_wild(_adv(seed), 0, 0, TABLE)
            self.assertEqual((r.pid, r.slot), (plain.pid, plain.slot))

    def test_hustle_level(self):
        lead = Lead(HUSTLE, 0, "M")
        for seed in range(1, 2 ** 32, 2 ** 32 // 301):
            r = generate_wild(seed, 0, 0, TABLE, None, lead)
            lo, hi = TABLE[r.slot][1:3]
            v = rolls(seed, 3)
            base = v[1] % (hi - lo + 1)
            if v[2] % 2 == 0:
                self.assertEqual(r.level, hi)
            else:
                self.assertEqual(r.level, lo + max(base - 1, 0))


# Recorded live (tools/lead_lab.py, BPEJ, TID/SID 21414/19477, 2026-11-30):
# (map, lead, [(press_seed, offset, pid, ivs, species, level)])
LIVE = [
    ((0, 25), {'ability': 28, 'nature': 11, 'gender': 'M', 'typed': None}, [
        ('63CCE2D3', 262, 'DC3A162B', '8/2/3/24/11/10', 354, 13),
        ('ED8B3E4A', 262, 'B78CA648', '25/8/14/17/16/24', 367, 12),
        ('888071F5', 262, 'BCA3B518', '22/15/13/14/7/8', 337, 12),
        ('4D92B6CE', 262, 'B78CA648', '25/8/14/17/16/24', 367, 13),
        ('812B89DA', 262, 'D59C95EB', '17/4/4/28/23/29', 337, 13),
        ('00AA27DB', 262, 'DF04A441', '12/14/9/20/27/12', 354, 13),
        ('59132AD6', 262, '6D66C67D', '27/0/19/25/8/20', 43, 13),
        ('E5C088EB', 262, 'DF04A441', '12/14/9/20/27/12', 43, 13),
    ]),
    ((0, 25), {'ability': 56, 'nature': 11, 'gender': 'F', 'typed': None}, [
        ('EDF33392', 262, '021D72B3', '4/15/23/2/9/19', 337, 12),
        ('5F2FD19D', 262, '5C1B607F', '19/21/28/16/0/29', 337, 12),
        ('15A8764C', 262, '397B5F9D', '10/11/0/29/1/22', 354, 13),
        ('1C88AC51', 262, '33214238', '21/5/31/13/5/3', 354, 13),
        ('7D6117ED', 262, '90D67F5A', '31/3/21/14/12/0', 286, 12),
        ('BE0B2CFA', 262, '7F5AB2ED', '15/23/27/3/21/31', 367, 13),
        ('00AB08B9', 262, 'EA4293C0', '29/19/17/11/27/6', 337, 12),
        ('697E0ACA', 262, '1F1A13E2', '11/17/5/1/23/26', 354, 13),
    ]),
    ((0, 25), {'ability': 9, 'nature': 11, 'gender': 'F', 'typed': [1, 3, 4, 6, 10, 11]}, [
        ('7D6117ED', 262, '90D67F5A', '31/3/21/14/12/0', 337, 13),
        ('A5EFC65C', 262, 'B9174171', '23/9/26/4/30/21', 286, 12),
        ('7CAFDD9F', 262, 'D058D59C', '29/28/23/11/14/27', 354, 13),
        ('582CAE00', 262, '93EAEC62', '27/11/25/5/3/23', 286, 12),
        ('B5F33A6C', 262, 'B9174171', '23/9/26/4/30/21', 367, 12),
        ('DFC2DB35', 262, 'CBAD85B3', '18/12/2/13/15/3', 353, 13),
        ('107C5848', 262, 'E186C0DB', '0/30/4/18/26/2', 354, 13),
        ('DF4030C5', 262, '54C6403C', '4/24/22/3/23/12', 337, 12),
    ]),
    ((0, 28), {'ability': 42, 'nature': 11, 'gender': '-', 'typed': [9, 11]}, [
        ('D59AE07E', 263, '6B29BB87', '16/22/14/12/24/29', 227, 16),
        ('C2CC5A19', 263, '13C744FD', '26/26/31/6/4/22', 308, 15),
        ('3CCC5B18', 263, '75305BD7', '17/14/12/31/15/22', 308, 15),
        ('DC8B408D', 263, 'BB877517', '10/21/3/22/14/16', 308, 14),
        ('219EB769', 263, '397B5F9D', '10/11/0/29/1/22', 308, 15),
        ('F83DB166', 262, '996BD0D9', '10/21/0/29/10/27', 218, 14),
        ('F4308475', 263, '8A3C8A7F', '26/7/5/15/26/16', 227, 16),
        ('B77BCE36', 263, '88890162', '27/16/2/0/2/1', 227, 16),
    ]),
    ((0, 25), {'ability': 55, 'nature': 11, 'gender': 'M', 'typed': None}, [
        ('A5EFC65C', 262, 'B9174171', '23/9/26/4/30/21', 354, 13),
        ('7CAFDD9F', 262, 'D058D59C', '29/28/23/11/14/27', 286, 12),
        ('74622F26', 262, 'ED84AB2C', '7/30/4/23/12/13', 354, 13),
        ('BC0A7673', 262, '8CB7E57B', '12/24/0/18/9/8', 286, 12),
        ('2FE5286F', 262, '74EBE19D', '28/30/20/19/6/6', 367, 12),
        ('A4BFDC04', 262, 'E19D3AD0', '9/7/30/30/20/28', 286, 12),
        ('7787E71B', 262, '31C3DF04', '12/20/27/7/1/23', 354, 13),
        ('5A8F2A54', 262, '387734AF', '0/17/22/10/17/28', 337, 12),
    ]),
]


class TestLiveLead(unittest.TestCase):
    def test_recorded(self):
        from rng.lead import from_cfg
        from rng.pokemon import fmt_ivs
        from rng.rom_data import RomData
        from rng.emerald_rng import advance
        from rng import sweet_scent_model as model
        rom = os.path.join(ROOT, "work", "emerald_jp.gba")
        if not os.path.exists(rom):
            self.skipTest("no ROM")
        rd = RomData(rom)
        for mp, lead_d, rows in LIVE:
            lead = from_cfg(lead_d)
            slots = rd.land_table(*mp)
            for press, off, pid, ivs, sp, lv in rows:
                p = model.predict(advance(int(press, 16), off), 21414, 19477, slots, model.profile_for("BPEJ"), lead)
                self.assertTrue(any(f"{v.pid:08X}" == pid and fmt_ivs(v.ivs) == ivs for v in p.variants), press)
                self.assertEqual((p.species, p.level), (sp, lv), press)


def _adv(seed):
    from rng.emerald_rng import advance
    return advance(seed, 1)


if __name__ == "__main__":
    unittest.main()
