import numpy as np
import pandas as pd
import pytest
from uci_points_model.point_sources import (
    CLASSES,
    TYPES,
    features,
    forecast,
    walk_forward,
)
from uci_points_model.recruitment import DATA, plan


def history():
    return pd.read_csv(DATA / "source_history.csv")


def test_source_reconciliation():
    h = history()
    assert len(h) == 325 and h.common.count() == 323
    for cols in (CLASSES, TYPES):
        np.testing.assert_allclose(h[cols].sum(axis=1), h.prior)
    original = pd.read_csv(DATA / "history.csv")
    pd.testing.assert_frame_equal(h[original.columns], original)
    assert np.isfinite(features(h, "mix_only")).all()


def test_no_future_leakage():
    h = history()
    pred = walk_forward(h)
    assert len(pred) == 273
    assert len(walk_forward(h[h.year >= 2021])) == 139
    altered = h.copy()
    altered.loc[(h.year >= 2024) & h.common.notna(), "common"] += 300
    new = walk_forward(altered)
    for col in ["total", "class_mix", "combined"]:
        np.testing.assert_allclose(
            new.loc[new.year <= 2024, col], pred.loc[pred.year <= 2024, col]
        )
    assert (pred.class_mix - pred.actual).abs().mean() == pytest.approx(
        60.017, abs=0.001
    )


def test_source_plan():
    h = history()
    c = pd.DataFrame(
        dict(
            rider=["A", "B"],
            prior=[100.0, 100.0],
            cost=[1.0, 1.0],
            class1=[0.0, 100.0],
            pro_hc=0.0,
            class2=[100.0, 0.0],
            championship=0.0,
            other=0.0,
        )
    )
    assert np.ptp(forecast(h, c, "total")) == 0
    values = forecast(h, c)
    best = plan(h, c, [], 1, 1, model="class_mix")
    assert best["riders"] == ["B"]
    assert best["expected_added"] == pytest.approx(max(values))
    assert plan(h, c, [], 2, 2, model="class_mix")["expected_added"] == pytest.approx(
        sum(values)
    )
    for invalid in [c.assign(other=1), c.assign(class1=-1), c.assign(class2=np.nan)]:
        with pytest.raises(ValueError):
            plan(h, invalid, [], 2, 2, model="class_mix")


def test_deep_shortlist():
    c = pd.DataFrame(
        dict(rider=list(map(str, range(69))), prior=np.arange(69.0), cost=1.0)
    )
    assert plan(history(), c, [], 1, 1)["riders"] == ["68"]
    with pytest.raises(ValueError):
        plan(history(), c.assign(rider="duplicate"), [], 1, 1)


def test_season_forecast():
    h = pd.read_csv(DATA / "season_history.csv")
    assert len(h) == 159 and h.team_points.notna().all()
    t = walk_forward(h, "team_points")
    assert len(t) == 141 and t.year.min() == 2022
    mae = t[["total", "class_mix"]].sub(t.actual, axis=0).abs()
    yearly = mae.groupby(t.year).mean()
    assert (yearly.total < yearly.class_mix).all()
    assert mae.total.mean() == pytest.approx(70.652, abs=0.001)
