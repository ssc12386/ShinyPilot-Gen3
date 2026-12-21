"""Keep only the IV outcomes that may count as hits, without changing calibration."""
from copy import copy
from .pokemon import STATS


def iv_options(pred):
    return [list(values) for values in dict.fromkeys(
        tuple(v.ivs[k] for k in STATS) for v in pred.variants)]


def qualified(pred, criteria):
    """Called only after the existing PID/reliability guard.

    A prediction's first variant can be the prediction itself. Never mutate it
    or the unfiltered variants referenced by the calibration model.
    """
    hits = [v for v in pred.variants if criteria.match(v)]
    if not hits:
        return None
    if len(hits) == len(pred.variants):
        return pred
    if any((v.pid, v.species, v.level) != (pred.pid, pred.species, pred.level)
           for v in pred.variants):
        return None
    result = copy(pred)
    result.variants = hits
    result.ivs = hits[0].ivs
    result.conditional = True
    result.excluded_ivs = [v.ivs for v in pred.variants if v not in hits]
    return result


def rejected_outcome(pred, mon, tid, sid):
    """A real encounter with the expected identity but an excluded IV roll."""
    return bool(getattr(pred, 'conditional', False) and mon and
                (mon['tid'], mon['sid'], mon['species'], mon['level'], mon['pid']) ==
                (tid, sid, pred.species, pred.level, pred.pid) and
                mon['ivs'] in pred.excluded_ivs)
