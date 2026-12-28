"""Point-source experiments for Continental to ProTeam moves. No optional dependencies."""

import numpy as np
import pandas as pd

CLASSES = ["class1", "pro_hc", "class2", "championship", "other"]
TYPES = ["one_day", "gc", "stage", "misc"]
MODELS = ("total", "mix_only", "class_mix", "format_mix", "combined")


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
    if model not in MODELS:
        raise ValueError("Unknown source model")
    total = frame[["prior"]].to_numpy(float)
    if not np.isfinite(total).all() or (total < 0).any():
        raise ValueError("Invalid prior points")
    parts = [total / 100]
    for cols, modes in [
        (CLASSES, ("mix_only", "class_mix", "combined")),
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


def walk_forward(frame, target="common", penalty=10.0):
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
        for model in MODELS:
            test[model] = forecast(train, test, model, target, penalty)
        out.append(test)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()
