"""Point-source experiments for Continental to ProTeam moves. No optional dependencies."""

import numpy as np
import pandas as pd

CLASSES = ["class1", "pro_hc", "class2", "championship", "other"]
TYPES = ["one_day", "gc", "stage", "misc"]
MODELS = ("total", "mix_only", "class_mix", "format_mix", "combined")


FIELD_MODELS = (
    "competition",
    "class_competition",
    "weighted",
    "depth",
    "coverage",
    "coverage_competition",
)


def field_feature(frame, model):
    """Signed, points-weighted field strength. Unrated points contribute zero."""
    if model not in FIELD_MODELS:
        raise ValueError("Invalid field model")
    column = "depth" if model == "depth" else "delta"
    cols = ["prior", "rated"] + ([] if model == "coverage" else [column])
    if not set(cols).issubset(frame):
        raise ValueError("Field inputs are missing")
    a = frame[cols].to_numpy(float)
    if (
        not np.isfinite(a).all()
        or (a[:, 1] < 0).any()
        or (a[:, 1] > a[:, 0] + 1e-6).any()
        or (len(cols) > 2 and (np.abs(a[:, 2]) > a[:, 1] + 1e-6).any())
    ):
        raise ValueError(
            "Rated points must lie between zero and the total. The absolute strength adjustment cannot exceed rated points."
        )
    return a[:, 1:] / 100 if model == "coverage_competition" else a[:, [-1]] / 100


def validate_sources(frame, columns):
    x = frame[columns].to_numpy(float)
    if (
        not np.isfinite(x).all()
        or (x < 0).any()
        or not np.allclose(x.sum(axis=1), frame.prior, rtol=0, atol=1e-4)
    ):
        raise ValueError("Each breakdown must be nonnegative and sum to prior points")
    return x


def features(frame, model):
    """One unit = 100 points. Equal class weights imply a total-only forecast."""
    if model not in MODELS + FIELD_MODELS:
        raise ValueError("Unknown source model")
    total = frame[["prior"]].to_numpy(float)
    if not np.isfinite(total).all() or (total < 0).any():
        raise ValueError("Invalid prior points")
    parts = [total / 100]
    if model in FIELD_MODELS:
        extra = field_feature(frame, model)
        if model == "weighted":
            return total / 100 + 0.5 * extra
        parts.append(extra)
    for cols, modes in [
        (CLASSES, ("mix_only", "class_mix", "combined", "class_competition")),
        (TYPES, ("format_mix", "combined")),
    ]:
        if model in modes:
            raw = validate_sources(frame, cols)
            if model == "mix_only":
                return np.divide(raw, total, out=np.zeros_like(raw), where=total > 0)
            parts.append((raw - total / len(cols)) / 100)
    return np.column_stack(parts)


def forecast(train, candidates, model="class_mix", target="common", penalty=10.0):
    """Ridge with a free intercept and fixed shrinkage on absolute point units."""
    train = train.dropna(subset=[target])
    if train.empty or penalty <= 0:
        raise ValueError("Need observed outcomes and a positive penalty")
    x, z = features(train, model), features(candidates, model)
    y = train[target].to_numpy(float)
    center = x.mean(axis=0)
    x = x - center
    beta = np.linalg.solve(x.T @ x + penalty * np.eye(x.shape[1]), x.T @ (y - y.mean()))
    return np.maximum(0, y.mean() + (z - center) @ beta)


def walk_forward(frame, target="common", penalty=10.0, models=MODELS):
    """Predict every intake after the seed year using only earlier known outcomes."""
    data = frame.dropna(subset=[target, "prior"]).copy()
    out = []
    for year in sorted(data.year.unique())[1:]:
        train = data[data.year < year]
        test = data[data.year == year].copy()
        test["actual"] = test[target]
        test["bands"] = test.band.map(train.groupby("band")[target].mean()).fillna(
            train[target].mean()
        )
        for model in models:
            test[model] = forecast(train, test, model, target, penalty)
        out.append(test)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def with_fields(candidates, lookup):
    """Use the frozen 2026 .1/.Pro result lookup, or explicit manual values for ID 0."""
    c = candidates.copy()
    ids = pd.to_numeric(c.fc_id, errors="coerce")
    if (
        not np.isfinite(ids).all()
        or (ids < 0).any()
        or (ids % 1 != 0).any()
        or ids[ids > 0].duplicated().any()
    ):
        raise ValueError("Use distinct FirstCycling IDs or 0 for manual entry")
    table = lookup.set_index("fc_id", verify_integrity=True)
    selected = ids > 0
    if not ids[selected].isin(table.index).all():
        raise ValueError("No scoring record found for an ID. Use 0 for manual entry.")
    if (c.loc[selected, ["rated", "delta"]] != 0).any().any():
        raise ValueError("Set manual fields to zero when using a FirstCycling ID")
    for col in ["rated", "delta"]:
        c[col] = c[col].astype(float)
        c.loc[selected, col] = ids[selected].map(table[col])
    field_feature(c, "weighted")
    return c
