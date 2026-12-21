"""Bounded retries for a user-selected, conditional wild encounter."""
from dataclasses import asdict
import json

import ability_names as abilities
from i18n import L
from rng.pokemon import STATS, nature_short
from rng.shiny_search import Criteria
from rng.wild_candidates import iv_options


def ticket(pred, criteria, args):
    if not getattr(pred, "conditional", False):
        return {}
    return {"retry": {"criteria": asdict(criteria), "ability": args.ability_id,
                      "first": max(2, args.min_wait), "last": args.max_wait}}


def attempts(runner, selected, initial, slots, say):
    """Try the chosen row first, then the same species under the original filters.

    The row limit is only a display limit. Do not reroll the game, expand the
    frame range, switch species, or retry any frame twice.
    """
    row = getattr(selected, "row", None)
    plan = row.get("retry") if isinstance(row, dict) else None
    if not plan:
        yield from initial
        return
    (wait, press, p), = initial
    first, last = plan["first"], plan["last"]
    crit = Criteria(**plan["criteria"])
    pair = abilities.pair(runner.rom, p.species)
    ability = abilities.resolve(pair, p.pid & 1)
    if not (2 <= first <= wait <= last <= 5000000 and
            row["press"] == f"{press:08X}" and getattr(p, "conditional", False) and
            row["iv_options"] == iv_options(p) and
            (not plan["ability"] or ability == plan["ability"])):
        raise RuntimeError(L("候选目标已变化，请重新读取当前位置。",
                             "Candidate changed. Read the current position again."))
    yield wait, press, p
    crit.species = [p.species]
    for lo, hi in ((wait + 1, last), (first, wait - 1)):
        if lo > hi:
            continue
        runner.c.call("LOAD", 2)
        say(L(f"[复核] 已回档，按原条件查找同种候选（{lo}～{hi} 帧）。",
              f"[Retry] Restored the ready state. Checking the same species and filters ({lo}–{hi} frames)."))
        def report(current, end):
            say(L(f"[复核] 正在查找下一个候选 {current}/{end} 帧",
                  f"[Retry] Searching for the next candidate, {current}/{end} frames"))

        _, candidates = runner.candidates(crit, lo, hi, 0, slots, progress=report)
        for frame, seed, candidate in candidates:
            if candidate.species != p.species:
                continue
            ability = abilities.resolve(pair, candidate.pid & 1)
            if plan["ability"] and ability != plan["ability"]:
                continue
            # Disk checkpoints and the progress bar must follow the new frame.
            import hunt_flow
            if hunt_flow.job is not None:
                hunt_flow.job.target_wait = frame
                hunt_flow.configure(hunt_flow.job)
                runner.checkpoint_every = hunt_flow.job.checkpoint_every
            data = dict(retried=True, wait=frame, press=f"{seed:08X}", pid=f"{candidate.pid:08X}",
                        species_id=candidate.species, species=runner.rom.name(candidate.species),
                        nature=nature_short(candidate.nature), gender=candidate.gender,
                        level=candidate.level, shiny=candidate.shiny, ability_id=ability,
                        ivs=[candidate.ivs[k] for k in STATS], iv_options=iv_options(candidate))
            say("WILDTRY\t" + json.dumps(data, ensure_ascii=False))
            say(L(f"[复核] 改试第 {frame} 帧，PID {data['pid']}。",
                  f"[Retry] Trying frame {frame}, PID {data['pid']}."))
            yield frame, seed, candidate
    runner.c.call("LOAD", 2)
    say(L("[复核] 搜索范围内没有命中，已恢复原位置。可以扩大范围或调整条件。",
          "[Retry] No hit in this range. Ready state restored. Widen the range or adjust your filters."))


def verified_targets(runner, rows, criteria, ready_seed, slots, fishing, limit, say):
    """An IV filter must hold for the encounter, not just a possible IV roll.

    Probe ambiguous rolls using normal inputs. Never commit a trial to slot 10.
    A row remains anchored to the original prediction even if a nearby press
    was required. The real hunt revalidates the exact IVs and identity again.
    """
    from copy import copy
    from rng.fishing_model import matches as fish_matches
    from rng.pokemon import fmt_ivs
    from rng.sweet_scent_model import matches_encounter
    checking = (any(v > 0 for v in (criteria.min_ivs or {}).values()) or
                any(v < 31 for v in (criteria.max_ivs or {}).values()))
    accepted = checked = missed = 0
    c = runner.c
    c.iv_origin = 0
    for wait, press, pred, ability in rows:
        if getattr(pred, "conditional", False) or (checking and not pred.ivs_certain):
            checked += 1
            say(L(f"[复核] 正在试遇第 {wait:,} 帧，已确认 {accepted} 个目标",
                  f"[Retry] Checking IVs at frame {wait:,}, {accepted} targets ready"))
            every = runner.checkpoint_every
            try:
                # Only a single rolling cursor is needed during the scan.
                # The normal per-target memory checkpoint list is not used.
                runner.checkpoint_every = 0
                c.iv_wait = wait
                c.call("IVBEGIN")
                if fishing:
                    trial = runner.trial(press_seed=press, max_wait=wait + 1000, target_frame=wait)
                    valid = fish_matches(pred, trial["mon"], runner.tid, runner.sid)
                else:
                    valid, _, _, _, trial = runner.resolve_scent(wait, press, pred, slots, ready_seed)
                mon = trial["mon"]
                valid = valid and matches_encounter(pred, mon, runner.tid, runner.sid)
                chosen = next((v for v in pred.variants if valid and v.pid == mon["pid"]
                               and v.ivs == mon["ivs"] and criteria.match(v)), None)
                runner.log.write("iv_preview", wait=wait, pid=f"{pred.pid:08X}",
                                 actual_pid=mon and f"{mon['pid']:08X}",
                                 actual_ivs=mon and fmt_ivs(mon["ivs"]), passed=chosen is not None)
            finally:
                c.iv_wait = None
                runner.checkpoint_every = every
                c.call("IVEND")
            if chosen is None:
                missed += 1
                continue
            pred = copy(pred)
            pred.ivs = chosen.ivs
            pred.variants = [chosen]
            pred.conditional = False
            pred.iv_verified = True
        yield wait, press, pred, ability
        accepted += 1
        if limit > 0 and accepted >= limit:
            break
    if checked:
        say(L(f"[复核] 试遇 {checked} 个候选，排除 {missed} 个不符结果，已恢复原位置。",
              f"[Retry] Checked {checked} candidates, excluded {missed}. Starting position restored."))
