"""Wild encounter generation for Emerald (Method H, Sweet Scent / grass).

Emerald wild generation, in RNG-call order (pokeemerald wild_encounter.c / pokemon.c),
assuming the lead Pokemon has NO ability that touches the RNG here
(Synchronize, Cute Charm, Static, Magnet Pull, Keen Eye, Intimidate, Hustle,
Pressure, Vital Spirit all add/alter calls -- not supported in the MVP):
  1. slot     = Random() % 100            (ChooseWildMonIndex_Land)
  2. level    = Random() % range + min    (ChooseWildMonLevel; always consumed)
  3. nature   = Random() % 25             (PickWildMonNature)
  4. repeat   lo = Random(); hi = Random(); pid = hi<<16 | lo
     until pid % 25 == nature              (CreateMonWithNature)
  5. iv1 = Random(); iv2 = Random()        (CreateMon -> IVs)

VBlank interruption (verified live on BPEJ, see logs/): the game also calls
Random() once per frame from the VBlank interrupt. When the PID reroll loop is
long, that interrupt can fire *inside* the generation and consume one value
anywhere in the sequence ("H-2 / H-4" style). `interrupt_at=n` models one extra
call inserted after the n-th generation call (n counted from 0 = before the
slot call). `None` = pure H-1.
"""
from dataclasses import dataclass
from .emerald_rng import LCRNG
from .pokemon import ivs_from_words, is_shiny, gender_of, shiny_value

LAND_SLOT_THRESHOLDS = [20, 40, 50, 60, 70, 80, 85, 90, 94, 98, 99, 100]
# Surfing (ChooseWildMonIndex_WaterRock): 60 / 30 / 5 / 4 / 1 %
WATER_SLOT_THRESHOLDS = [60, 90, 95, 99, 100]


def land_slot(r):
    v = r % 100
    for i, t in enumerate(LAND_SLOT_THRESHOLDS):
        if v < t:
            return i
    return 11


def water_slot(r):
    v = r % 100
    for i, t in enumerate(WATER_SLOT_THRESHOLDS):
        if v < t:
            return i
    return 4


@dataclass
class WildResult:
    seed: int            # RNG state before the first generation call
    slot: int
    level_rand: int
    nature: int
    pid: int
    ivs: dict
    calls: int           # RNG calls consumed by the generation (incl. interrupt)
    pid_rerolls: int
    shiny: bool
    psv: int
    interrupt_at: int = None
    level: int = None
    species: int = None
    gender: str = None


class _Rng(LCRNG):
    def __init__(self, seed, interrupt_at):
        super().__init__(seed)
        self.gen_calls = 0
        self.interrupt_at = interrupt_at

    def gen16(self):
        if self.interrupt_at is not None and self.gen_calls == self.interrupt_at:
            self.next16()  # the interrupt's Random() call, value discarded
            self.interrupt_at = None
        self.gen_calls += 1
        return self.next16()


def generate_wild(seed, tid=0, sid=0, slots=None, interrupt_at=None, lead=None, slot_roll=None):
    """slots: optional list of (species, min_lv, max_lv, gender_ratio) for the
    map: 12 entries = land table, 5 entries = surfing table (same call order,
    only the slot percentages differ); entries may be None (not reachable).
    lead: rng.lead.Lead (Emerald lead ability and/or RSE Safari mode) or None.
    slot_roll: Random() -> slot (default: land / surfing by len(slots))."""
    from .lead import SYNCHRONIZE, CUTE_CHARM, LEVEL_UP
    rng = _Rng(seed, interrupt_at)
    slot = None
    ab = lead.ability if lead else None
    if lead is not None and lead.typed is not None:              # Static / Magnet Pull
        if rng.gen16() % 2 == 0 and 0 < len(lead.typed) < 12:
            slot = lead.typed[rng.gen16() % len(lead.typed)]
    if slot is None:
        roll = slot_roll or (water_slot if slots is not None and len(slots) == 5 else land_slot)
        slot = roll(rng.gen16())
    entry = slots[slot] if slots and slot < len(slots) else None
    letter = entry[4] if entry and len(entry) > 4 else None     # FRLG Tanoby Unown (rng/unown.py)
    lr = rng.gen16()
    level_up = None
    if ab in LEVEL_UP:
        level_up = rng.gen16() % 2 == 0                         # True: max level
    charm = None
    if ab == CUTE_CHARM and (entry is None or entry[3] not in (0, 254, 255)):
        if rng.gen16() % 3 != 0:
            charm = lead.charm_gender
    synced = False
    ratio = entry[3] if entry else None
    rerolls = 0
    if letter is not None:
        # no nature roll; PID high half first, rerolled until the letter fits
        from .unown import letter_of
        while True:
            hi = rng.gen16()
            lo = rng.gen16()
            pid = (hi << 16) | lo
            if letter_of(pid) == letter:
                break
            rerolls += 1
        nature = pid % 25
    else:
        # RSE ChooseWildMonNature rolls the feeder chance even with no
        # Pokeblock. The slot and level have already been drawn here.
        if lead is not None and lead.safari:
            rng.gen16()
        if ab == SYNCHRONIZE and rng.gen16() % 2 == 0:
            nature, synced = lead.nature, True
        else:
            nature = rng.gen16() % 25
        while True:
            lo = rng.gen16()
            hi = rng.gen16()
            pid = (hi << 16) | lo
            if pid % 25 == nature and (charm is None or ratio is None or gender_of(pid, ratio) == charm):
                break
            rerolls += 1
    iv1 = rng.gen16()
    iv2 = rng.gen16()
    res = WildResult(seed=seed, slot=slot, level_rand=lr, nature=nature, pid=pid,
                     ivs=ivs_from_words(iv1, iv2), calls=rng.calls, pid_rerolls=rerolls,
                     shiny=is_shiny(pid, tid, sid), psv=shiny_value(pid, tid, sid),
                     interrupt_at=interrupt_at)
    res.synced, res.charm, res.level_up = synced, charm, level_up
    res.letter = letter
    if entry:
        sp, lo_lv, hi_lv, ratio = entry[:4]
        lo_lv, hi_lv = min(lo_lv, hi_lv), max(lo_lv, hi_lv)
        r = lr % (hi_lv - lo_lv + 1)
        if level_up:
            r = hi_lv - lo_lv
        elif level_up is False and r:
            r -= 1
        res.species = sp
        res.level = lo_lv + r
        res.gender = gender_of(pid, ratio)
    return res


def generate_wild_h1(seed, tid=0, sid=0, slots=None):
    return generate_wild(seed, tid, sid, slots, None)


def generate_method1(seed, tid=0, sid=0):
    """Static/starter Method 1: pid lo, pid hi, iv1, iv2."""
    rng = LCRNG(seed)
    lo = rng.next16()
    hi = rng.next16()
    pid = (hi << 16) | lo
    iv1 = rng.next16()
    iv2 = rng.next16()
    return {"pid": pid, "ivs": ivs_from_words(iv1, iv2), "nature": pid % 25,
            "shiny": is_shiny(pid, tid, sid)}


def find_generating_seed(pid, ivs, seeds, tid=0, sid=0, allow_interrupt=True, slots=None, lead=None,
                         slot_roll=None):
    """Given candidate pre-generation states [(idx, seed)], return those whose
    generation (optionally with one interrupt call) reproduces pid+ivs."""
    hits = []
    for idx, s in seeds:
        base = generate_wild(s, tid, sid, slots, None, lead, slot_roll)
        if base.pid == pid and base.ivs == ivs:
            hits.append((idx, s, base))
            continue
        if allow_interrupt:
            for n in range(base.calls + 1):
                r = generate_wild(s, tid, sid, slots, n, lead, slot_roll)
                if r.pid == pid and r.ivs == ivs:
                    hits.append((idx, s, r))
                    break
    return hits
