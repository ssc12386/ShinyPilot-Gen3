import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from automation.wild_retry import attempts, ticket
from rng import fishing_model as fish
from rng import sweet_scent_model as scent
from rng.emerald_rng import advance
from rng.pokemon import STATS
from rng.shiny_search import Criteria
from rng.wild_candidates import iv_options, qualified, rejected_outcome

# Only slot 9 contains Ralts on Route 102. No ROM or save data needed.
SLOTS = [(1, 3, 3, 127)] * 9 + [(392, 4, 4, 127)] + [(1, 3, 3, 127)] * 2


def ralts():
    return Criteria(species=[392], gender="F", nature=15,
                    min_ivs=dict(zip(STATS, (20, 20, 20, 31, 20, 31))))


def encounter(p):
    return dict(pid=p.pid, ivs=p.ivs, species=p.species, level=p.level, tid=12, sid=34)


class WildIVs(unittest.TestCase):
    def test_all_three_iv_timings_and_selected_row(self):
        from main import SelectedCriteria
        from gui import selected_identity
        import json
        for seed, expected in ((0x615B18D3, [27, 26, 31, 31, 29, 31]),
                               (0x5D9008E4, [26, 22, 25, 31, 29, 31]),
                               (0xFB7AA061, None)):
            profile = scent.RS_PROFILE
            base = scent.predict(seed, 12, 34, SLOTS, profile)
            original = iv_options(base)
            crit = ralts()
            def rows(c):
                return list(scent.iter_press_seeds(advance(seed, -288), 30, 30, c,
                                                   12, 34, SLOTS, offset=258, profile=profile))
            ((w, press, pred),) = rows(crit)
            self.assertTrue(pred.conditional)
            self.assertEqual(len(pred.variants), 1)
            self.assertEqual(pred.ivs, pred.variants[0].ivs)
            if expected:
                self.assertEqual(iv_options(pred), [expected])
            row = dict(press=f"{press:08X}", species_id=392, level=4, shiny=pred.shiny,
                       pid=f"{pred.pid:08X}", ivs=iv_options(pred)[0], iv_options=iv_options(pred),
                       **ticket(pred, crit, SimpleNamespace(ability_id=None, min_wait=30, max_wait=45)))
            selected = SelectedCriteria(json.loads(selected_identity(row)))
            ((_, _, again),) = rows(selected)
            for variant in base.variants:
                actual = encounter(variant)
                self.assertEqual(scent.matches_encounter(again, actual, 12, 34), crit.match(variant))
                self.assertEqual(rejected_outcome(again, actual, 12, 34), not crit.match(variant))
                self.assertFalse(scent.matches_encounter(again, dict(actual, species=1), 12, 34))
                self.assertFalse(scent.matches_encounter(again, actual, 12, 35))
            self.assertEqual(iv_options(base), original)
            with self.assertRaises(RuntimeError):
                rows(SelectedCriteria(dict(row, pid="00000000")))

    def test_fish_does_not_accept_wrong_iv_or_change_calibration(self):
        p = fish.predict_gen(0x5D9008E4, fish.OLD, 12, 34, [(392, 4, 4, 127)]*10)
        self.assertTrue(p.reliable)
        p.fish = object()
        original = iv_options(p)
        c = qualified(p, ralts())
        self.assertIs(c.fish, p.fish)
        self.assertEqual(iv_options(c), [[26, 22, 25, 31, 29, 31]])
        self.assertTrue(fish.matches(c, encounter(c), 12, 34))
        self.assertFalse(fish.matches(c, encounter(p), 12, 34))
        self.assertEqual(iv_options(p), original)
        self.assertIs(qualified(p, Criteria()), p)
        self.assertIsNone(qualified(p, Criteria(min_ivs={'hp':31})))

    def test_bounded_retry_reuses_filters_and_wraps_once(self):
        p = qualified(scent.predict(0x615B18D3, 12, 34, SLOTS, scent.RS_PROFILE), ralts())
        args = SimpleNamespace(ability_id=28, min_wait=10, max_wait=14)
        row = dict(press="00000005", iv_options=iv_options(p), **ticket(p, ralts(), args))
        r = Mock()
        r.rom.ability.side_effect = lambda sp, bit: (28, 36)[bit]
        r.rom.name.return_value = 'Ralts'
        from copy import copy
        other = copy(p)
        other.pid ^= 1
        def candidates(crit, start, end, limit, slots, progress=None):
            self.assertEqual(crit, ralts())
            self.assertEqual(limit, 0)
            return 5, [(start, 42, other), (end, 20, p)]
        r.candidates.side_effect = candidates
        output = []
        seq = attempts(r, SimpleNamespace(row=row), [(12, 5, p)], SLOTS, output.append)
        self.assertEqual(next(seq), (12, 5, p))
        r.candidates.assert_not_called()
        self.assertEqual([w for w, _, _ in seq], [14, 11])
        self.assertEqual([c.args[1:3] for c in r.candidates.call_args_list], [(13,14), (10,11)])
        r.c.call.assert_called_with("LOAD", 2)
        self.assertEqual(sum(m.startswith("WILDTRY\t") for m in output), 2)
        with self.assertRaises(RuntimeError):
            list(attempts(r, SimpleNamespace(row=row), [(12, 6, p)], SLOTS, output.append))

    def test_unconditional_and_unreliable(self):
        p = scent.predict(0x615B18D3, 12, 34, SLOTS, scent.RS_PROFILE)
        self.assertIs(qualified(p, Criteria()), p)
        self.assertEqual(ticket(p, Criteria(), None), {})
        rng = Mock()
        self.assertEqual(list(attempts(rng, Criteria(), [(2, 1, p)], SLOTS, print)), [(2, 1, p)])
        rng.candidates.assert_not_called()
        p.reliable = False
        with patch.object(scent, "predict", return_value=p):
            self.assertEqual(list(scent.iter_press_seeds(0, 2, 2, Criteria(), 12, 34, SLOTS)), [])

    def test_slot_optimization_equivalent_to_full_prediction(self):
        for slots in (SLOTS, [(392,4,4,127)] + SLOTS[:4]):
            crit = Criteria(species=[392], min_ivs={"spa":20})
            raw = [scent.predict(advance(100, w+258),12,34,slots,scent.RS_PROFILE) for w in range(2000)]
            expected = [w for w,p in enumerate(raw) if p.reliable and any(crit.match(v) for v in p.variants)]
            actual = list(scent.iter_press_seeds(100,0,1999,crit,12,34,slots,offset=258,
                                                limit=0,profile=scent.RS_PROFILE))
            self.assertEqual([w for w,_,_ in actual], expected)
            self.assertTrue(all(crit.match(v) for _,_,p in actual for v in p.variants))


class IVPreview(unittest.TestCase):
    def setUp(self):
        from automation.wild_retry import verified_targets
        self.check = verified_targets
        self.p = scent.predict(0x5D9008E4, 12, 34, SLOTS, scent.RS_PROFILE)
        self.hit = qualified(self.p, ralts())
        self.runner = SimpleNamespace(tid=12, sid=34, checkpoint_every=2000,
                                      c=Mock(), log=Mock(), resolve_scent=Mock())

    def test_iv_preview_rejects_before_limit_and_pins_exact_roll(self):
        from main import SelectedCriteria
        from gui import selected_identity
        import json
        runner = self.runner
        first, good = encounter(self.p), encounter(self.hit)
        self.assertNotEqual(first['ivs'], good['ivs'])
        runner.resolve_scent.side_effect = [(True, 0, 0, 0, {'mon': mon}) for mon in
                                            (first, dict(good, sid=35), good)]
        rows = [(i, 100+i, self.hit, 0) for i in range(30, 35)]
        ((frame, _, actual, _),) = self.check(runner, rows, ralts(), 10, SLOTS, False, 1, Mock())
        self.assertEqual(frame, 32)
        self.assertTrue(actual.iv_verified)
        self.assertFalse(actual.conditional)
        self.assertTrue(self.hit.conditional)
        self.assertEqual(runner.resolve_scent.call_count, 3)
        self.assertEqual([c[0][0] for c in runner.c.call.call_args_list], ['IVBEGIN', 'IVEND'] * 3)
        row = dict(iv_verified=True, species_id=actual.species, pid=f'{actual.pid:08X}',
                   level=actual.level, shiny=actual.shiny, ivs=iv_options(actual)[0])
        selected = SelectedCriteria(json.loads(selected_identity(row)))
        self.assertTrue(selected.match(actual))
        self.assertFalse(selected.match(self.p))

    def test_iv_preview_error_restores_menu_and_settings(self):
        self.runner.resolve_scent.side_effect = RuntimeError('cancel')
        with self.assertRaisesRegex(RuntimeError, 'cancel'):
            list(self.check(self.runner, [(30, 101, self.hit, 0)], ralts(), 10, SLOTS, False, 0, Mock()))
        self.runner.c.call.assert_called_with('IVEND')
        self.assertEqual(self.runner.checkpoint_every, 2000)
        self.assertIsNone(self.runner.c.iv_wait)

    def test_iv_preview_not_required_without_iv_filter(self):
        rows = [(30, 101, self.p, 0)]
        self.assertEqual(list(self.check(self.runner, rows, Criteria(), 10, SLOTS, False, 0, Mock())), rows)
        self.runner.c.call.assert_not_called()
        self.assertGreater(len(iv_options(self.p)), 1)

    def test_iv_cursor_reuses_only_an_earlier_primary_press(self):
        import hunt_flow
        c = SimpleNamespace(iv_wait=3010, iv_origin=0)
        def run(wait):
            return hunt_flow.chain(c, ('LOAD 2', f'PRESSAT ABCD1234 A 1 {wait + 1000}', 'WATCH'), 15, True)
        with patch.object(hunt_flow, '_chain') as raw:
            raw.return_value = [{}, {'waited': '3010'}]
            run(3010)
            self.assertEqual(c.iv_origin, 3010)
            self.assertEqual(raw.call_args[0][1][0], 'LOAD 2')
            # Neighbouring offset adjustment must not move the scan cursor.
            run(3009)
            self.assertEqual(raw.call_args[0][1][:2], ('LOAD 2', 'PRESSAT ABCD1234 A 1 4009'))
            c.iv_wait = 3032
            raw.return_value = [{}, {'waited': '22'}]
            run(3032)
            self.assertEqual(raw.call_args[0][1][:2], ('MLOAD ivcursor', 'PRESSAT ABCD1234 A 1 1022 0 ivcursor 3010 -1'))
            self.assertEqual(c.iv_origin, 3032)
            c.iv_wait = 3020
            run(3020)
            self.assertEqual(raw.call_args[0][1][0], 'LOAD 2')
            self.assertEqual(c.iv_origin, 0)
