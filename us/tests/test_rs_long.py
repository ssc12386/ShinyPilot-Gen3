"""Route 102 Sweet Scent regressions and Method H equivalence."""
import unittest
from rng import sweet_scent_model as model
from rng.emerald_rng import advance
from rng.encounter_predictor import generate_wild
from rng.lead import Lead
from rng.shiny_search import Criteria
from rng.wild_candidates import iv_options, rejected_outcome

SLOTS = [(1, 3, 3, 127)] * 9 + [(392, 4, 4, 127)] + [(1, 3, 3, 127)] * 2
STRICT = Criteria(species=[392], gender="F", nature=15,
                  min_ivs={"hp":20, "atk":20, "def":20, "spa":31, "spd":20, "spe":31})


class LongerRS(unittest.TestCase):
    def test_route102_real_outcomes(self):
        for code in ("AXVJ", "AXPJ", "AXVE", "AXPE"):
            for seed, calls, pid, ivs in (
                    (0x287C08BF, 51, 0xC6D45D52, [20,20,28,31,23,31]),
                    (0x97849BD9, 63, 0x3F77FF76, [21,29,22,31,25,31]),
                    (0x5EB5ADDA, 111, 0x7E24C466, [30,31,23,31,29,31])):
                prof = model.profile_for(code)
                self.assertEqual(generate_wild(seed, 50649, 29158, SLOTS).calls, calls)
                [(w, press, p)] = model.iter_press_seeds(
                    advance(seed, -288), 30, 30, STRICT, 50649, 29158, SLOTS, offset=258, profile=prof)
                self.assertTrue(p.conditional)
                self.assertEqual((p.pid, p.species, p.gender, p.nature), (pid, 392, "F", 15))
                self.assertEqual(iv_options(p), [ivs])

    def test_wrong_live_iv_roll_is_not_a_hit(self):
        [(w, press, p)] = model.iter_press_seeds(
            advance(0x121C6880, -288), 30, 30, STRICT, 50649, 29158, SLOTS,
            offset=258, profile=model.RS_PROFILE)
        self.assertEqual(iv_options(p), [[28,27,22,31,23,31]])
        for a in (None, 74):
            m = generate_wild(0x121C6880, 50649, 29158, SLOTS, a)
            mon = dict(tid=50649, sid=29158, pid=m.pid, species=392, level=4, ivs=m.ivs)
            self.assertFalse(model.matches_encounter(p, mon, 50649, 29158))
            self.assertTrue(rejected_outcome(p, mon, 50649, 29158))

    def test_fast_iv_draws_match_independent_generation(self):
        for i in range(500):
            seed = advance(0x415, i)
            p = model.predict(seed, 1, 2, SLOTS, model.RS_PROFILE)
            self.assertEqual(p.reliable, p.calls <= 119)
            for actual, timing in zip(p.variants, (None, p.calls-2, p.calls-1, 120)):
                self.assertEqual(actual, generate_wild(seed, 1, 2, SLOTS, timing))

    def test_safari_and_schedules(self):
        safari = Lead(0, 0, "F", safari=True)
        schedule = [advance(0x617, i*2) for i in range(600)]
        for lead in (None, safari):
            crit = Criteria(nature=0)
            full = [model.predict(advance(s, 258), 1, 2, SLOTS, model.RS_PROFILE, lead)
                    for s in schedule]
            if lead:
                self.assertTrue(all(not p.reliable for p in full if p.calls > 37))
            expected = [w for w,p in enumerate(full) if p.reliable and crit.match(p)]
            self.assertTrue(expected)
            rows = model.iter_press_seeds(0, 0, 599, crit, 1, 2, SLOTS, 258, 0,
                                          profile=model.RS_PROFILE, schedule=schedule, lead=lead)
            self.assertEqual([w for w,s,p in rows], expected)
