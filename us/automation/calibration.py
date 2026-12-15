"""Calibrate the Sweet Scent delay from real encounters.

Given the RNG state at the frame A was pressed, the per-frame seed trace and the
Pokemon that actually appeared, find which LCRNG state generated it and
therefore how many RNG advances separate "A pressed" from "generation start".
"""
from rng.emerald_rng import advance, distance
from rng.encounter_predictor import find_generating_seed


def locate_generation(press_seed, trace, mon, tid, sid, slack=100, slots=None, lead=None):
    """Return dict(offset, gen_seed, result) or None.

    offset = number of LCRNG advances from press_seed (the seed read at the
    start of the frame where A was held) to the state right before the
    encounter-slot Random() call.
    """
    end = trace[-1]
    total = distance(press_seed, end) + slack
    if total > 100000:
        return None
    cands = [(k, advance(press_seed, k)) for k in range(total)]
    hits = find_generating_seed(mon["pid"], mon["ivs"], cands, tid, sid, True, slots, lead)
    if not hits:
        return None
    k, s, r = hits[0]
    return {"offset": k, "gen_seed": s, "result": r, "window": distance(press_seed, end),
            "all_offsets": [h[0] for h in hits]}
