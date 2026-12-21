"""Sweet Scent prediction model per game, calibrated live (VBA-RR, read-only).

Common to all tested games: generation starts a constant number of RNG
advances (OFFSET) after the seed read at the start of the frame where A is
pressed on Sweet Scent, and the PID/IV sequence is Method H (slot, level,
nature, PID reroll loop, IV1, IV2). A frame interrupt (VBlank Random()) can
insert ONE extra call; where it lands is a *timing* effect: it depends on the
length of the reroll loop AND shifts a little from map to map.

The model therefore returns every plausible outcome ("variants") for a seed:
  * bands far from a boundary have one variant;
  * near a boundary both neighbouring variants are kept.
A prediction is `reliable` when all variants share the PID (so shiny, nature,
gender, species, level are certain). Search narrows the IV variants to those
matching the filters; only the retained outcomes can count as live hits.

Measured (logs/, config/addresses_<code>.json):
  BPEE Emerald JP: offset 262 (17/17). calls<=120 -> before IV1;
                   longer -> inside the PID loop (~call 120): PID uncertain.
  FRLG JP (BPRJ/BPGJ): offset 504 on 2/3/1/22ばんどうろ (34 trials).
                   none: <=37 everywhere (<=69 on Route 3)
                   before IV2: 67 (Route 1), 79..127 (Route 2)
                   before IV1: 145..235 (Route 3)
                   the extra call was always AFTER the PID loop.
"""
from copy import copy
from .emerald_rng import advance, next_state
from .pokemon import ivs_from_words
from .wild_candidates import qualified
from .encounter_predictor import generate_wild

# band = (max_calls, [interrupt options], pid_certain)
# interrupt option: None | "before_iv1" | "before_iv2" | int (absolute call index)
PROFILES = {
    # >120 calls: seen at call 120 and (route survey, 112/118) right before IV1
    # caves (offsets 256..269, cave survey 2026-11-27): with short loops (7..33
    # calls) the extra call also fell right before IV2 -> keep both IV outcomes
    "BPEE": {"offset": 262, "bands": [(120, ["before_iv1", "before_iv2"], True),
                                      (10 ** 6, [120, "before_iv1"], False)]},
    # 80..115: LeafGreen routes 15/24 (offset 256 state) showed no extra call
    "BPRJ": {"offset": 504, "bands": [(37, [None], True),
                                      (115, [None, "before_iv2"], True),
                                      (157, ["before_iv2", "before_iv1"], True),
                                      # caves (LeafGreen Power Plant-era survey, 2026-11-27):
                                      # before IV2 seen at 159/161/163/177 calls as well,
                                      # so both IV outcomes are kept (the PID is the same)
                                      (235, ["before_iv1", "before_iv2"], True),
                                      (10 ** 6, ["before_iv1"], False)]},
}
PROFILES["BPGJ"] = PROFILES["BPRJ"]  # LeafGreen: same engine (verified live on Route 2)
# US FireRed / LeafGreen: same engine and bands as JP; the offset is always measured live
PROFILES["BPRE"] = PROFILES["BPGE"] = PROFILES["BPRJ"]
PROFILES["BPEJ"] = PROFILES["BPEE"]   # JP codes: the offline regression data was recorded on JP ROMs
# RS: all 18 land-encounter routes per game validated (288 calibration samples).
# Offsets 257..259; NPC interference can still invalidate a target (Route 117).
# Delay is always measured in the running game.
# In ordinary R/S encounters the modeled call-120 interrupt cannot change
# the PID before call 120. Retain all three IV timings through that band.
# Safari has an extra roll and has not been validated beyond the older limit.
RS_IV_TIMINGS = [None, "before_iv1", "before_iv2"]
RS_PROFILE = {"offset": 258, "bands": [(119, RS_IV_TIMINGS, True),
                                      (10 ** 6, RS_IV_TIMINGS + [120], False)]}
RS_SPECIAL_PROFILE = {"offset": 258, "bands": [(37, RS_IV_TIMINGS, True),
                                              (10 ** 6, RS_IV_TIMINGS + [120], False)]}
PROFILES["AXVE"] = RS_PROFILE
PROFILES["AXPE"] = RS_PROFILE
# FRLG Tanoby Chambers, wild Unown (letter loop, rng/unown.py): 40/40 live
# trials (FireRed, Liptoo Chamber, 2026-12-01) fit with NO extra call at all,
# loops of 6..176 calls. Longer loops were not seen -> not trusted.
UNOWN_PROFILE = {"offset": 264, "bands": [(180, [None], True),
                                          (10 ** 6, [None, "before_iv1", "before_iv2"], False)]}
DEFAULT_OFFSET = 262
DEFAULT_PROFILE = PROFILES["BPEE"]
PROFILES["AXVJ"] = PROFILES["AXPJ"] = RS_PROFILE


def profile_for(code):
    return PROFILES.get(code, DEFAULT_PROFILE)


def _gen(gen_seed, tid, sid, slots, base, opt, lead=None, slot_roll=None):
    if opt is None:
        return base
    if opt == "before_iv1":
        return generate_wild(gen_seed, tid, sid, slots, base.calls - 2, lead, slot_roll)
    if opt == "before_iv2":
        return generate_wild(gen_seed, tid, sid, slots, base.calls - 1, lead, slot_roll)
    return generate_wild(gen_seed, tid, sid, slots, opt, lead, slot_roll)


def _rs_variants(base):
    """Only the IV words change. Avoid rolling the same PID loop twice."""
    second = advance(base.seed, base.calls)
    first = advance(base.seed, base.calls - 1)
    third = next_state(second)
    h2, h4 = copy(base), copy(base)
    h2.interrupt_at, h4.interrupt_at = base.calls - 2, base.calls - 1
    h2.calls = h4.calls = base.calls + 1
    h2.ivs = ivs_from_words(second >> 16, third >> 16)
    h4.ivs = ivs_from_words(first >> 16, third >> 16)
    return [base, h2, h4]


def predict(gen_seed, tid, sid, slots=None, profile=None, lead=None, slot_roll=None):
    """Most likely outcome, with .variants (all plausible outcomes),
    .reliable (PID certain) and .ivs_certain (one IV outcome only).
    lead: Emerald lead ability (rng/lead.py) or None."""
    profile = profile or DEFAULT_PROFILE
    base = generate_wild(gen_seed, tid, sid, slots, None, lead, slot_roll)
    if base.letter is not None:
        profile = UNOWN_PROFILE
    elif profile is RS_PROFILE and (lead is not None or slot_roll is not None):
        profile = RS_SPECIAL_PROFILE
    for max_calls, opts, pid_certain in profile["bands"]:
        if base.calls <= max_calls:
            break
    if profile is RS_PROFILE:
        variants = _rs_variants(base)
        if not pid_certain:
            variants.append(_gen(gen_seed, tid, sid, slots, base, 120, lead, slot_roll))
    else:
        variants = [_gen(gen_seed, tid, sid, slots, base, o, lead, slot_roll) for o in opts]
    r = variants[0]
    r.variants = variants
    r.reliable = pid_certain and len({v.pid for v in variants}) == 1
    r.ivs_certain = len({tuple(v.ivs.values()) for v in variants}) == 1
    return r


def matches_actual(pred, pid, ivs):
    """True if the real Pokemon equals one of the predicted variants."""
    return any(v.pid == pid and v.ivs == ivs for v in getattr(pred, "variants", [pred]))


def matches_encounter(pred, mon, tid, sid):
    """A repeated PID/IV sequence must not hide a different slot or level."""
    return bool(mon) and mon['tid'] == tid and mon['sid'] == sid and \
        mon['species'] == pred.species and mon['level'] == pred.level and \
        matches_actual(pred, mon['pid'], mon['ivs'])


def iter_press_seeds(ready_seed, min_wait, max_wait, criteria, tid, sid, slots=None,
                     offset=DEFAULT_OFFSET, limit=10, reliable_only=True, progress=None,
                     profile=None, schedule=None, lead=None):
    """Yield (frame_wait, press_seed, prediction) as soon as each is found.

    schedule: optional list of the seeds at the start of each frame after the
    ready state (needed when the menu does not advance exactly 1 per frame).
    Without it, 1 advance per frame is assumed (verified for Emerald).
    Only matching variants are carried forward for actual encounter checks.
    """
    found = 0
    if schedule is not None:
        max_wait = min(max_wait, len(schedule) - 1)
        seeds = (schedule[w] for w in range(min_wait, max_wait + 1))
    else:
        def arith():
            s = advance(ready_seed, min_wait)
            for _ in range(min_wait, max_wait + 1):
                yield s
                s = next_state(s)
        seeds = arith()
    # On a normal lead the first random call chooses the slot. Skip the
    # expensive PID rerolls for other species, keeping the exact same schedule.
    allowed = None
    if slots and lead is None and getattr(criteria, 'species', None) and len(slots) in (5, 12):
        from .encounter_predictor import land_slot, water_slot
        roll = water_slot if len(slots) == 5 else land_slot
        allowed = {i for i, entry in enumerate(slots) if entry and entry[0] in criteria.species}
    # R/S Sweet Scent uses the third draw for nature on both land and water.
    # Never assume this for a lead modifier, Safari, or letter-specific slot.
    nature = None
    if (profile is RS_PROFILE and lead is None and
            not any(e and len(e) > 4 for e in slots or ())):
        nature = getattr(criteria, "nature", None)
    for w, press in zip(range(min_wait, max_wait + 1), seeds):
        if progress and w % 20000 == 0:
            progress(w, max_wait)
        gen_seed = advance(press, offset)
        if allowed is not None and roll(next_state(gen_seed) >> 16) not in allowed:
            continue
        if nature is not None and (advance(gen_seed, 3) >> 16) % 25 != nature:
            continue
        r = predict(gen_seed, tid, sid, slots, profile, lead)
        r = qualified(r, criteria) if r.reliable or not reliable_only else None
        if r is not None:
            yield (w, press, r)
            found += 1
            if limit > 0 and found >= limit:
                return


def search_press_seeds(*args, **kw):
    return list(iter_press_seeds(*args, **kw))
