import itertools
import numpy as np
import pandas as pd
import pytest

from scripts.rebuild_recruitment import old_scope, profile_scope, latest, cutoff
from uci_points_model.recruitment import (
    DATA,
    added,
    band,
    category,
    expected_gain,
    plan,
    score,
)


def test_payouts():
    assert score(category("2.HC", "historic"), "stage", 5) == 3
    assert score(category("2.Pro", "current"), "gc", 1) == 250
    assert score("1", "race", 25) == 3
    assert score("1", "race", 26) == 0
    assert score(category("2.UWT", "Tour de France"), "stage", 1) == 210
    assert score(category("1.UWT", "Paris-Roubaix"), "race", 1) == 800
    assert np.isnan(score(category("2.UWT", "unknown"), "gc", 1))
    assert np.isnan(score(category("NC", "unknown"), "race", 1))
    assert score(category("NC", "unknown", False, True, "B"), "race", 1) == 25
    assert np.isnan(score("1", "gc", 0))
    assert np.isnan(score("1", "unknown", 1))


def test_classifications():
    assert old_scope("2.1", 125, "") == "gc"
    assert old_scope("2.1", 14, "") == "stage"
    assert old_scope("2.1", 3, "") == "lead"
    assert old_scope("2.1", np.nan, "") == "unresolved"
    for value in [
        "stage-4-kom",
        "stage-1-youth",
        "stage-3-points",
        "stage-gc",
        "prologue-points",
    ]:
        assert profile_scope(value) == "unknown"
    assert profile_scope("stage-3b") == "stage"
    assert profile_scope("gc") == "gc"


def test_current_ledger():
    f = latest()
    positive = f[f.published.ge(0)]
    assert len(positive) > 40000
    assert positive.current.eq(positive.published).all()
    assert not f.duplicated(["race_id", "unit", "scope", "id"]).any()
    assert f.penalty.le(0).all()
    assert not f.current.lt(0).any()


def test_removal():
    assert cutoff(pd.Series([100] * 20), 21) == 0
    assert cutoff(pd.Series([100] * 20 + [23, 8]), 21) == 23
    np.testing.assert_equal(added([100, 23, 10], 23), [77, 0, 0])


def test_joint_expectation():
    roster = np.array([10.0, 25.0, 30.0] + [100.0] * 17)
    pools = [
        np.array([0.0, 12.0, 24.0, 45.0]),
        np.array([1.0, 21.0, 36.0]),
        np.array([0.0, 15.0, 33.0]),
    ]
    results = [
        sum(sorted([*roster, *r])[-20:]) - sum(roster)
        for r in itertools.product(*pools)
    ]
    assert expected_gain(roster, pools) == pytest.approx(
        [np.mean(results), np.mean(np.array(results) == 0)]
    )


def test_budget_and_replacement():
    h = pd.DataFrame(dict(prior=[100, 200], common=[35.0, 50.0]))
    c = pd.DataFrame(
        dict(rider=["A", "B", "C"], prior=[110, 120, 220], cost=[11, 10, 20])
    )
    assert plan(h, c, [], 21, 2)["riders"] == ["A", "B"]
    assert plan(h, c, [20] * 19 + [0], 21, 2)["riders"] == ["C"]
    assert plan(h, c, [], 11, 1)["riders"] == ["B"]
    assert plan(h, c, [], 9, 1)["riders"] == []
    assert plan(h, c, [100] * 20, 21, 2)["riders"] == []
    for bad in [
        c.assign(cost=0),
        c.assign(rider="one"),
        c.assign(prior=np.nan),
        c.assign(prior=0),
    ]:
        with pytest.raises(ValueError):
            plan(h, bad, [], 50, 1)


def test_walk_forward_snapshot():
    h = pd.read_csv(DATA / "history.csv")
    assert set(h.year) == set(range(2017, 2027))
    assert h.prior.map(band).eq(h.band).all()
    assert h.loc[h.year == 2017, "forecast"].isna().all()
    assert h.common.isna().equals(h.increment.isna())
    assert h.loc[h.year == 2026, "year2"].isna().all()
    for y in range(2018, 2027):
        past = h[h.year < y]
        current = h[h.year == y]
        assert np.allclose(current.baseline, past.increment.mean(), atol=1e-5)
        means = past.groupby("band").increment.mean()
        assert np.allclose(
            current.forecast,
            current.band.map(means).fillna(past.increment.mean()),
            atol=1e-5,
        )


def test_prior_leader_breaks_equal_cost_band_ties():
    h = pd.DataFrame(dict(prior=[200], common=[30]))
    c = pd.DataFrame(dict(rider=["A", "B"], prior=[210, 250], cost=[10, 10]))
    assert plan(h, c, [], 10, 1)["riders"] == ["B"]
