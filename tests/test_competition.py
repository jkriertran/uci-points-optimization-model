import numpy as np
import pandas as pd
import pytest
from scripts.rebuild_competition import rate_fields, rating_lookup, aggregate
from uci_points_model.recruitment import DATA, plan
from uci_points_model.point_sources import features, forecast, walk_forward, with_fields


def entrants():
    return pd.DataFrame(
        {"year": 2024, "event": "race", "id": range(33), "rating": np.arange(33) * 20.0}
    )


def test_field_removes_self_and_counts_each_opponent_once():
    x = entrants()
    x.loc[0, "rating"] = np.nan
    y = rate_fields(pd.concat([x, x])).set_index("id")
    for i in x.id:
        rivals = x[x.id != i].rating.dropna()
        for n in (10, 30):
            strongest = rivals.nlargest(n)
            expected = ((strongest - 100) / (strongest + 100)).mean()
            assert y.loc[i, f"strength{n}"] == pytest.approx(expected)
        assert y.loc[i, "known"] == len(rivals)
        assert y.loc[i, "opponents"] == 32
    x.loc[32, "rating"] = 1.0
    assert rate_fields(x).set_index("id").loc[32, "strength10"] == pytest.approx(
        y.loc[32, "strength10"]
    )


def test_sparse_opposition_and_unrated_points():
    x = entrants()
    assert rate_fields(x.iloc[:20]).strength10.isna().all()
    x.loc[10:, "rating"] = np.nan
    y = rate_fields(x).set_index("id")
    assert pd.isna(y.loc[0, "strength10"]) and pd.notna(y.loc[32, "strength10"])
    a = pd.DataFrame(
        dict(
            year=2027,
            rider_id="a",
            published=[100, 10, -5],
            strength10=[np.nan, 0.5, 0.9],
            strength30=np.nan,
        )
    )
    g = aggregate(a, "published").rename(columns={"points": "prior"})
    assert g.rated.item() == 10 and g.delta.item() == 5
    assert features(g, "weighted").item() == pytest.approx(1.125)


def test_opponents_use_previous_year_only():
    ledger = pd.DataFrame(
        dict(
            year=[2022, 2023, 2024, 2025],
            id="a",
            rider="Rider A",
            current=[20, 33, 700, 999],
        )
    )
    f = pd.DataFrame(
        dict(
            year=[2024, 2024],
            event="example",
            id=["a", "b"],
            rider=["Rider A", "Rider B"],
        )
    )
    y = rating_lookup(ledger, f).set_index("id")
    assert y.loc["a", "rating"] == 33 and pd.isna(y.loc["b", "rating"])


def test_automatic_lookup_and_budget():
    table = pd.read_csv(DATA / "field_scores_2026.csv")
    assert table.fc_id.is_unique and len(table) == 1280
    c = pd.DataFrame(
        dict(
            rider=["A", "B"],
            fc_id=[0, 0],
            rated=100.0,
            prior=100.0,
            delta=[-50.0, 50.0],
            cost=10.0,
        )
    )
    h = pd.read_csv(DATA / "source_history.csv")
    for m in ("weighted", "competition"):
        best = plan(h, c, [], 10, 1, model=m)
        assert best["riders"] == ["B"]
        assert best["expected_added"] == pytest.approx(forecast(h, c, m)[1])
    a = c.iloc[:1].assign(fc_id=166633, rated=0.0, delta=0.0)
    assert with_fields(a, table).rated.item() == 77
    for bad in [
        a.assign(prior=50.0),
        a.assign(fc_id=-1),
        a.assign(fc_id=9999999),
        a.assign(rated=1.0),
        c.assign(delta=110.0),
        c.assign(rated=np.nan),
        pd.concat([a, a], ignore_index=True),
    ]:
        with pytest.raises(ValueError):
            with_fields(bad, table)


def test_forward_results_and_no_leakage():
    h = pd.read_csv(DATA / "season_history.csv")
    assert (h.delta.abs() <= h.rated + 1e-6).all() and (h.rated <= h.prior + 1e-6).all()
    models = ("total", "class_mix", "weighted", "competition")
    t = walk_forward(h, "team_points", models=models)
    assert len(t) == 141
    errors = t[list(models)].sub(t.actual, axis=0).abs()
    np.testing.assert_allclose(
        errors.mean(), [70.652, 71.795, 68.774, 69.231], atol=0.001
    )
    for _, e in errors.groupby(t.year):
        assert e.weighted.mean() < e.total.mean()
    h.loc[h.year >= 2025, "team_points"] += 500
    alt = walk_forward(h, "team_points", models=models)
    np.testing.assert_allclose(
        t.loc[t.year <= 2025, list(models)], alt.loc[alt.year <= 2025, list(models)]
    )
