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
gender, species, level are certain). IV conditions are only accepted when
every variant satisfies them; a live hit counts when the real IVs equal one
of the variants.

Measured (logs/, config/addresses_<code>.json):
  BPEE Emerald JP: offset 262 (17/17). calls<=120 -> before IV1;
                   longer -> inside the PID loop (~call 120): PID uncertain.
  FRLG JP (BPRJ/BPGJ): offset 504 on 2/3/1/22ばんどうろ (34 trials).
                   none: <=37 everywhere (<=69 on Route 3)
                   before IV2: 67 (Route 1), 79..127 (Route 2)
                   before IV1: 145..235 (Route 3)
                   the extra call was always AFTER the PID loop.
"""
from .emerald_rng import advance, next_state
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
# Short loops admit H1/H2/H4 IV outcomes; longer loops are excluded.
RS_PROFILE = {"offset": 258, "bands": [(37, [None, "before_iv1", "before_iv2"], True),
                                      (10 ** 6, [None, "before_iv1", "before_iv2", 120], False)]}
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


def predict(gen_seed, tid, sid, slots=None, profile=None, lead=None, slot_roll=None):
    """Most likely outcome, with .variants (all plausible outcomes),
    .reliable (PID certain) and .ivs_certain (one IV outcome only).
    lead: Emerald lead ability (rng/lead.py) or None."""
    profile = profile or DEFAULT_PROFILE
    base = generate_wild(gen_seed, tid, sid, slots, None, lead, slot_roll)
    if base.letter is not None:
        profile = UNOWN_PROFILE
    for max_calls, opts, pid_certain in profile["bands"]:
        if base.calls <= max_calls:
            break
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
    A candidate is accepted only if EVERY plausible variant meets the criteria.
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
    for w, press in zip(range(min_wait, max_wait + 1), seeds):
        if progress and w % 20000 == 0:
            progress(w, max_wait)
        r = predict(advance(press, offset), tid, sid, slots, profile, lead)
        if (r.reliable or not reliable_only) and all(criteria.match(v) for v in r.variants):
            yield (w, press, r)
            found += 1
            if limit > 0 and found >= limit:
                return


def search_press_seeds(*args, **kw):
    return list(iter_press_seeds(*args, **kw))
