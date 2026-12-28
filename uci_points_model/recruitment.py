"""Men's road ranking scenarios. Tables from UCI Part II, E1026, pp. 84–93."""

from pathlib import Path
import json
import re
import unicodedata
from functools import lru_cache
from itertools import combinations

import numpy as np
import pandas as pd

from .point_sources import forecast

SCALE = json.loads(Path(__file__).with_name("road_scale_2026.json").read_text())
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "recruitment"


def key(s):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s)).lower())


@lru_cache(maxsize=12000)
def category(cat, name, u23=False, tt=False, nc=None):
    if cat in ("NC", "CN", "CC", "WC", "CM", "JO", "Olympics"):
        typ = {"CN": "NC", "CM": "WC", "JO": "WC", "Olympics": "WC"}.get(cat, cat)
        if typ == "NC" and not u23:
            if nc not in ("A", "B"):
                return None
            typ += "-" + nc
        return typ + ("-U23" if u23 else "") + ("-ITT" if tt else "")
    if cat in ["1.UWT", "2.UWT"]:
        s = key(name)
        if s == "tourdefrance":
            return "Tour"
        if s in ["giroditalia", "lavuelta", "vueltaaespana", "lavueltaciclistaaespana"]:
            return "GT"
        if re.search(
            "milanosanremo|rondevanvlaanderen|parisroubaix|liegebastogneliege|illombardia",
            s,
        ):
            return "Monument"
        if re.search(
            "downunder|uaetour|stradebianche|parisnice|tirreno|wevelgem|inflandersfields|amstel|flechewallonne|dauphine|auvergne|romandie|tourdesuisse|quebec|montreal",
            s,
        ):
            return "WT500"
        if re.search(
            "greatocean|omloop|catalunya|brugge|bruges|depanne|e3|dwarsdoor|itzulia|paisvasco|eschborn|copenhagen|sansebastian|pologne|renewi|enecotour|binckbank|cyclassics|bretagne|guangxi",
            s,
        ):
            return "WT400"
        return None
    if cat in ["1.Pro", "2.Pro", "1.HC", "2.HC"]:
        return "Pro"
    return cat[2:] if cat in ("1.1", "2.1", "1.2", "2.2", "1.2U", "2.2U") else None


def score(code, scope, place):
    """An unsupported result must stay missing, distinct from a finish outside the scale."""
    if not code or pd.isna(place) or place < 1 or int(place) != place:
        return np.nan
    if scope == "secondary" and code in ("GT", "Tour"):
        return score(code, "stage", place) if place <= 3 else 0
    if scope not in ("stage", "gc", "race", "lead"):
        return np.nan
    table = SCALE.get(code + ("-" + scope if scope in ("stage", "lead") else ""))
    if table is None:
        return np.nan
    return table[int(place) - 1] if place <= len(table) else 0


def added(points, cutoff):
    """Cutoff is best reserve when removing, worst counted rider when adding."""
    return np.maximum(0.0, np.asarray(points) - cutoff)


BANDS = ("<50", "50–99", "100–199", "200+")


def band(points):
    return BANDS[int(np.searchsorted([50, 100, 200], points, side="right"))]


def expected_gain(base, pools):
    """Integrate top-20 gains over exact independent empirical distributions."""
    # Between two adjacent point values the number above the threshold is constant.
    # Track the distribution of qualifying recruits at each threshold, then
    # cap their number by the available scoring slots.
    levels = np.unique(np.concatenate([base, *pools, [0.0]]))
    thresholds = levels[1:]
    free = np.searchsorted(base, thresholds)
    dist = np.ones((1, len(thresholds)))
    zero = 1.0
    for pool in pools:
        prob = 1.0 - np.searchsorted(pool, thresholds) / len(pool)
        zero *= np.searchsorted(pool, base[0], side="right") / len(pool)
        dist = np.vstack([dist * (1 - prob), np.zeros_like(prob)]) + np.vstack(
            [np.zeros_like(prob), dist * prob]
        )
    counts = np.arange(len(pools) + 1)[:, None]
    return float(
        np.diff(levels) @ (dist * np.minimum(counts, free)).sum(axis=0)
    ), float(zero)


def plan(history, candidates, roster, budget, slots, *, model="bands"):
    """Maximize expected first-year incremental points. Ties favor lower cost, then higher prior points."""
    if (
        len(candidates) > 75
        or slots not in (1, 2, 3)
        or candidates.rider.duplicated().any()
    ):
        raise ValueError("Use up to 75 distinct riders and 1–3 open places")
    if not np.isfinite(roster).all() or not np.isfinite(budget) or budget < 0:
        raise ValueError("Invalid roster or budget")
    base = np.sort(np.r_[np.maximum(roster, 0), np.zeros(20)])[-20:]
    if model not in (
        "bands",
        "total",
        "class_mix",
        "competition",
        "class_competition",
        "weighted",
    ):
        raise ValueError("Unknown recruitment model")
    means = None if model == "bands" else forecast(history, candidates, model)
    pools = {}
    bands = {}
    labels = []
    for i, r in enumerate(candidates.itertuples()):
        if (
            not str(r.rider).strip()
            or pd.isna(r.rider)
            or not np.isfinite([r.prior, r.cost]).all()
            or r.cost <= 0
            or r.prior < 0
        ):
            raise ValueError("Check rider names, points and cost")
        label = band(r.prior)
        if label not in bands:
            pool = history.loc[
                history.prior.dropna().map(band).reindex(history.index).eq(label),
                "common",
            ].dropna()
            if pool.empty or not np.isfinite(pool).all() or pool.min() < 0:
                raise ValueError("No valid observations for this points band")
            bands[label] = np.sort(pool.to_numpy())
        pool = bands[label]
        if means is None:
            name = label
            pools[name] = pool
        else:
            # Preserve the empirical zero mass and relative spread when scaling.
            # Never invent point support in an all-zero historical band.
            if pool.mean() == 0 and means[i] > 0:
                raise ValueError(
                    "No positive outcomes in this band to scale. Use bands or expand the sample."
                )
            name = (label, float(means[i]))
            pools[name] = pool * (means[i] / pool.mean()) if pool.mean() > 0 else pool
        labels.append(name)
    best = {"riders": [], "cost": 0, "expected_added": 0.0, "zero_probability": 1.0}
    estimates = {}
    best_prior = 0.0
    costs = candidates.cost.to_numpy(float)
    priors = candidates.prior.to_numpy(float)
    for n in range(1, min(len(labels), slots) + 1):
        for ids in combinations(range(len(labels)), n):
            cost = sum(float(costs[i]) for i in ids)
            if cost > budget:
                continue
            selected = tuple(sorted(labels[i] for i in ids))
            if selected not in estimates:
                estimates[selected] = expected_gain(base, [pools[k] for k in selected])
            mean, zero = estimates[selected]
            prior_total = sum(float(priors[i]) for i in ids)
            if (round(mean, 9), -cost, prior_total) > (
                round(best["expected_added"], 9),
                -best["cost"],
                best_prior,
            ):
                best_prior = prior_total
                best = dict(
                    riders=candidates.iloc[list(ids)].rider.tolist(),
                    cost=cost,
                    expected_added=mean,
                    zero_probability=zero,
                )
    return best
