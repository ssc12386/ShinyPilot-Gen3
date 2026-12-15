"""Search RNG indices for a wild (H-1) encounter matching user criteria."""
from dataclasses import dataclass
from .emerald_rng import next_state
from .encounter_predictor import generate_wild_h1
from .pokemon import STATS
from i18n import L  # noqa: E402


@dataclass
class Criteria:
    shiny: bool = False
    nature: int = None          # 0..24
    gender: str = None          # "M" / "F"
    min_ivs: dict = None        # {"atk": 31, ...}  IV >= value
    max_ivs: dict = None        # {"spe": 0, ...}   IV <= value  (min == max -> exact)
    slots: list = None          # allowed slot indices
    species: list = None        # allowed species ids (needs slot table)

    def problems(self, slot_table=None):
        """Human-readable reasons the criteria cannot be satisfied (empty = OK)."""
        probs = []
        if self.nature is not None and not (0 <= self.nature < 25):
            probs.append(L("性格编号必须在 0-24", "The nature number must be 0-24"))
        for bound in (self.min_ivs or {}, self.max_ivs or {}):
            for k, v in bound.items():
                if k not in STATS:
                    probs.append(L(f"未知能力项 {k}", f"Unknown stat {k}"))
                elif not (0 <= v <= 31):
                    probs.append(L(f"{k} 个体值 {v} 超出 0-31", f"{k} IV {v} is outside 0-31"))
        for k, lo in (self.min_ivs or {}).items():
            hi = (self.max_ivs or {}).get(k)
            if hi is not None and lo > hi:
                probs.append(L(f"{k} 个体值下限 {lo} 大于上限 {hi}", f"{k} IV lower bound {lo} is above the upper bound {hi}"))
        if self.slots is not None and any(not (0 <= s < 12) for s in self.slots):
            probs.append(L("槽位编号必须在 0-11", "Slot numbers must be 0-11"))
        if (self.gender or self.species) and not slot_table:
            probs.append(L("性别/种类条件需要地图遭遇表，当前不可用", "Gender/species conditions need the map's encounter table, which is not available"))
        if slot_table:
            allowed = [s for s in (self.slots if self.slots is not None else range(len(slot_table)))
                       if s < len(slot_table) and slot_table[s]
                       and (not self.species or slot_table[s][0] in self.species)]
            if not allowed:
                probs.append(L("当前地图遭遇表中没有满足种类/槽位条件的宝可梦", "No Pokémon in this map's encounter table meets the species/slot conditions"))
            elif self.gender and not any(_gender_possible(slot_table[s][3], self.gender) for s in allowed):
                probs.append(L("满足条件的槽位中没有能为该性别的宝可梦（例如无性别或单一性别）", "No Pokémon in the matching slots can have that gender (e.g. genderless or single-gender)"))
        return probs

    def match(self, r):
        if self.shiny and not r.shiny:
            return False
        if self.nature is not None and r.nature != self.nature:
            return False
        if self.slots is not None and r.slot not in self.slots:
            return False
        if self.species and r.species not in self.species:
            return False
        if self.gender and r.gender != self.gender:
            return False
        for k, v in (self.min_ivs or {}).items():
            if r.ivs[k] < v:
                return False
        for k, v in (self.max_ivs or {}).items():
            if r.ivs[k] > v:
                return False
        return True


def _gender_possible(ratio, g):
    if ratio == 255:
        return False
    if ratio == 254:
        return g == "F"
    if ratio == 0:
        return g == "M"
    return True


def search(start_seed, start_index, count, criteria, tid, sid, slot_table=None, limit=20):
    """Scan `count` advances starting at start_seed (which has index start_index).

    Returns list of (index, seed, WildResult); seed is the RNG state immediately
    before the first generation call.
    """
    out = []
    s = start_seed
    for i in range(count):
        r = generate_wild_h1(s, tid, sid, slot_table)
        if criteria.match(r):
            out.append((start_index + i, s, r))
            if len(out) >= limit:
                break
        s = next_state(s)
    return out
