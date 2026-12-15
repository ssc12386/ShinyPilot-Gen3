"""Fishing (Old / Good / Super Rod) prediction, from the press of SELECT
(rod registered) to the wild Pokemon, in RNG advances after the seed read at
the start of the frame where SELECT is held.

Game logic (pret field_player_avatar.c, Task_Fishing; wild_encounter.c):
  GetRodOut   minRounds = 1 + Random() % {1, 3, 6}[rod]
  round r:    dots = Random() % 10 + (4 if r == 0 else 1), max 10; one dot
              per 20 frames, then
              r == 0: CheckForBite: Random() & 1 -> no bite ("Not even a
                      nibble"). Emerald: a Suction Cups / Sticky Hold lead
                      first rolls Random() % 100 > 14 (bite, no 2nd roll).
                      Later rounds always bite.
  RSE only:   "Oh! A bite!" waits for A (the bridge presses it 3 frames
              later, past a lag frame); then CheckMoreDots:
                rounds < minRounds        -> another round (no Random)
                rounds < 2                -> p = Random() % 100; another
                                             round if {0, 10, 30}[rod] > p
                                             (moreDotsChance[rod][roundsPlayed = 1])
  FRLG:       no A, no more rounds: straight to "A Pokemon's on the hook!".
  hook text:  the bridge lets it print, presses A after HOOK_WAIT (100)
              frames; then FishingWildEncounter: slot = Random() % 100 (rod
              slots), level, then the same Method H generation as Sweet Scent.
              (Emerald / RS Route 119: one extra Random() for Feebas first.)

Timing constants are RNG advances (1 per frame from the VBlank interrupt plus
the calls above), measured live (tools/fish_lab.py, 2026-11-30):
  Emerald Route 102: 56/56 trials (Old 20, Good 20, Super 16) reproduced
  Ruby Route 102: 32/32 (Old, Super) with the same constants
  FireRed Pallet Town: 16/16 (Old)
Every hunt checks them again with its own calibration trials.
"""
from dataclasses import dataclass, field

from .emerald_rng import advance
from i18n import L  # noqa: E402

OLD, GOOD, SUPER = 0, 1, 2
ROD_NAMES = {OLD: L("破旧钓竿", "Old Rod"), GOOD: L("好钓竿", "Good Rod"), SUPER: L("厉害钓竿", "Super Rod")}
ROD_ITEMS = {262: OLD, 263: GOOD, 264: SUPER}
MIN_ROUNDS_MOD = (1, 3, 6)
MORE_DOTS = ((0, 0), (40, 10), (70, 30))
# fishing table slots per rod and their Random() % 100 thresholds
ROD_SLOTS = {OLD: ((70, 0), (100, 1)),
             GOOD: ((60, 2), (80, 3), (100, 4)),
             SUPER: ((40, 5), (80, 6), (95, 7), (99, 8), (100, 9))}
SUCTION_CUPS, STICKY_HOLD = 21, 60

# RNG advances after the press seed (see the module doc):
#   rod:   GetRodOut call               dots1: first dots call
#   bite:  CheckForBite call, after the dots call + 20 * (dots + 1)
#   a:     bite call (round 1) / end of the dots (later rounds) -> CheckMoreDots
#   more:  CheckMoreDots -> next dots call
#   hook:  CheckMoreDots -> slot call (FRLG: bite call -> slot call)
RSE_TIMING = {"rod": 1, "dots1": 63, "bite": 1, "a": 5, "next_bite": 0, "more": 1, "hook": 103}
FRLG_TIMING = {"rod": 1, "dots1": 63, "bite": 1, "a": 5, "next_bite": 0, "more": 1, "hook": 104}


def timing_for(code):
    return dict(FRLG_TIMING if code[:3] in ("BPR", "BPG") else RSE_TIMING)


# Where the VBlank interrupt's extra Random() lands in the generation (see
# rng/sweet_scent_model.py). Fishing, measured: no extra call or right before
# IV2 (loops of 17..67 calls), before IV1 (177 calls); the PID was always the
# real one. Longer loops are not trusted (the call could fall inside the loop).
FISH_BANDS = [(200, [None, "before_iv2", "before_iv1"], True),
              (10 ** 6, [None, "before_iv2", "before_iv1"], False)]


@dataclass
class FishResult:
    ok: bool                      # a Pokemon is hooked (False: no bite)
    gen_seed: int = None          # state right before the slot call
    gen_index: int = None         # advances after the press seed
    rounds: int = 0
    dots: list = field(default_factory=list)
    min_rounds: int = None
    reason: str = ""


def _rand(press, k):
    """Value returned by the Random() call made at state index k."""
    return advance(press, k + 1) >> 16


def simulate(press, rod, code, timing=None, feebas_call=False, lead_ability=None):
    """Where the wild Pokemon is generated for a press of SELECT at `press`."""
    t = timing or timing_for(code)
    frlg = code[:3] in ("BPR", "BPG")
    sticky = code == "BPEE" and lead_ability in (SUCTION_CUPS, STICKY_HOLD)
    res = FishResult(ok=False, min_rounds=1 + _rand(press, t["rod"]) % MIN_ROUNDS_MOD[rod])
    d = t["dots1"]
    g = None
    for r in range(8):
        dots = min(_rand(press, d) % 10 + (4 if r == 0 else 1), 10)
        res.dots.append(dots)
        end = d + 20 * (dots + 1)
        res.rounds = r + 1
        if r == 0:
            b = end + t["bite"]
            if sticky and _rand(press, b) % 100 > 14:
                pass                                  # bite on the ability roll
            else:
                if sticky:
                    b += 1                            # second roll
                if _rand(press, b) & 1:
                    res.reason = "no_bite"
                    return res
            if frlg:
                g = b + t["hook"]
                break
            m = b + t["a"]
        else:
            m = end + t["next_bite"] + t["a"]
        if res.rounds < res.min_rounds:
            d = m + t["more"]
            continue
        if res.rounds < 2:
            if MORE_DOTS[rod][res.rounds] > _rand(press, m) % 100:
                d = m + 1 + t["more"]
                continue
            g = m + 1 + t["hook"]
        else:
            g = m + t["hook"]
        break
    if g is None:
        res.reason = "too_many_rounds"
        return res
    if feebas_call:
        g += 1
    res.ok = True
    res.gen_index = g
    res.gen_seed = advance(press, g)
    return res


def fish_slot(r, rod):
    v = r % 100
    for thr, slot in ROD_SLOTS[rod]:
        if v < thr:
            return slot
    return ROD_SLOTS[rod][-1][1]


def generate(gen_seed, rod, tid, sid, table, interrupt_at=None, lead=None):
    """Method H generation with the rod's slot roll. `table` = the 10-entry
    fishing table [(species, min, max, ratio)] (or None). lead: Emerald lead
    ability (rng/lead.py; Static / Magnet Pull do not act on a rod)."""
    from .encounter_predictor import generate_wild
    return generate_wild(gen_seed, tid, sid, table, interrupt_at, lead, lambda r: fish_slot(r, rod))


def predict_gen(gen_seed, rod, tid, sid, table, lead=None):
    """Generation with its plausible VBlank-interrupt variants (.variants,
    .reliable = PID certain, .ivs_certain)."""
    base = generate(gen_seed, rod, tid, sid, table, None, lead)
    for max_calls, opts, pid_certain in FISH_BANDS:
        if base.calls <= max_calls:
            break
    variants = []
    for o in opts:
        n = None if o is None else base.calls - (1 if o == "before_iv2" else 2)
        variants.append(base if n is None else generate(gen_seed, rod, tid, sid, table, n, lead))
    r = variants[0]
    r.variants = variants
    r.reliable = pid_certain and len({v.pid for v in variants}) == 1
    r.ivs_certain = len({tuple(v.ivs.values()) for v in variants}) == 1
    return r


def predict(press, rod, code, tid, sid, table, timing=None, feebas_call=False, lead_ability=None, lead=None):
    """(FishResult, prediction or None)."""
    s = simulate(press, rod, code, timing, feebas_call, lead_ability)
    if not s.ok:
        return s, None
    p = predict_gen(s.gen_seed, rod, tid, sid, table, lead)
    p.fish = s
    return s, p


def matches(pred, mon, tid, sid):
    return bool(mon) and pred is not None and mon["tid"] == tid and mon["sid"] == sid and \
        mon["species"] == pred.species and mon["level"] == pred.level and \
        any(v.pid == mon["pid"] and v.ivs == mon["ivs"] for v in pred.variants)
