"""Construct pre-season opponent ratings and score held-out ProTeam intakes."""

from pathlib import Path
import argparse
import numpy as np
import pandas as pd
from uci_points_model.recruitment import key, ROOT
from uci_points_model.point_sources import forecast
from scripts.rebuild_recruitment import latest

# 2020 PCS profile to Korf field crosswalk. Blocks identify race editions,
# not individual stage results. The archive distinguishes national events by block.
BRIDGE = {
    "porec-trophy": 1671,
    "giro-della-regione-friuli-venezia-giulia": 402,
    "nc-austria2": 1137,
    "national-championships-austria-u23-itt": 1136,
    "gp-kranj": 1570,
    "milano-torino": 1438,
    "tour-of-rwanda": 1731,
    "la-tropicale-amissa-bongo": 2154,
    "turul-romaniei": 837,
    "settimana-internazionale-coppi-e-bartali": 1023,
    "memorial-marco-pantani": 1096,
    "giro-dell-emilia": 1219,
    "nc-italy-u23": 812,
    "sibiu-cycling-tour": 1543,
    "gran-trittico-lombardo": 1466,
    "nc-italy-u23-itt": 809,
    "tour-of-mevlana": 493,
    "grand-prix-central-anatolia": 757,
    "grand-prix-velo-erciyes-me": 808,
    "grand-prix-world-s-best-high-altitude": 936,
    "grand-prix-mount-erciyes-2200-mt": 991,
    "nc-russia": 1159,
    "tour-of-malopolska": 645,
    "tour-de-serbie": 1034,
    "european-championships-mu": 1107,
    "nc-czech-republic2": 1148,
    "nc-czech-republic-u23-itt": 1147,
    "national-championships-czech-republic-u23-road-rac": 1145,
    "nc-belgium-u23": 503,
    "carpathia-couriers-paths": 1064,
    "nc-estonia-itt": 1191,
    "baltic-chain-tour": 1302,
    "puchar-ministra-obrony-narodowej": 1579,
    "nc-norway-itt": 1572,
    "tour-of-rhodes": 1665,
}
FIELD = ["year", "event", "id"]


def name_token(s):
    return "".join(
        sorted(
            key(x)
            for x in str(s)
            .replace("ø", "o")
            .replace("Ø", "O")
            .replace("Æ", "Ae")
            .replace("æ", "ae")
            .replace("-", " ")
            .split()
        )
    )


def unique_names(df):
    pairs = df[["id", "rider"]].dropna().drop_duplicates().copy()
    pairs["name"] = pairs.rider.map(name_token)
    pairs = pairs[["id", "name"]].drop_duplicates()
    return pairs[
        ~pairs.duplicated("id", False)
        & ~pairs.duplicated("name", False)
        & pairs.name.ne("")
    ]


def rating_lookup(ledger, fields):
    # Year y fields only get y-1 results. Match across providers in 2021 and 2026.
    prior = (
        ledger.groupby(["year", "id"])
        .current.sum(min_count=1)
        .dropna()
        .rename("rating")
        .reset_index()
    )
    prior.year += 1
    for year in [2021, 2026]:
        old = unique_names(ledger[ledger.year == year - 1])
        new = unique_names(fields[fields.year == year])
        mapping = old.merge(new, on="name", validate="1:1").set_index("id_x").id_y
        ix = prior.year == year
        prior.loc[ix, "id"] = prior.loc[ix, "id"].map(mapping)
    return fields.drop_duplicates(FIELD)[FIELD].merge(
        prior.dropna(), on=["year", "id"], how="left", validate="m:1"
    )


def rate_fields(f):
    """Score top opponents, dropping the focal rider even if he is top-ranked."""
    f = (
        f.drop_duplicates(FIELD)
        .sort_values(["year", "event", "rating"], ascending=[True, True, False])
        .copy()
    )
    g = f.groupby(["year", "event"], sort=False)
    f["opponents"] = g.id.transform("size") - 1
    f["known"] = g.rating.transform("count") - f.rating.notna().astype(int)
    rank = g.cumcount()
    value = (f.rating - 100) / (f.rating + 100)
    for n in [10, 30]:
        top = (
            value.where(rank < n, 0)
            .groupby([f.year, f.event], sort=False)
            .transform("sum")
        )
        backup = (
            value.where(rank == n)
            .groupby([f.year, f.event], sort=False)
            .transform("max")
        )
        score = (top + (backup - value).where(rank < n, 0)) / n
        f[f"strength{n}"] = score.where((f.known >= n) & (f.opponents >= 20))
    return f


def historical(inputs, ledger):
    raw = pd.read_csv(
        inputs / "roads",
        sep=";",
        decimal=",",
        low_memory=False,
        usecols=[
            "year",
            "competition",
            "country",
            "age",
            "fullname",
            "rank",
            "jr_u23_elite_masters",
            "classification",
        ],
    )
    raw = raw[
        raw.jr_u23_elite_masters.isin(["Elite", "Under 23"])
        & raw.year.between(2016, 2020)
    ].copy()
    raw["unit"] = (
        (raw["rank"] == 1)
        | raw.competition.ne(raw.competition.shift())
        | raw.year.ne(raw.year.shift())
    ).cumsum()
    raw["id"] = raw.fullname + "|" + raw.country + "|" + raw.age.astype(str)
    raw["event"] = np.where(
        raw.classification.str.startswith("2.", na=False),
        "tour/" + raw.competition,
        "race/" + raw.unit.astype(str),
    )
    cross = raw.drop_duplicates("unit").set_index("unit")
    early = ledger[ledger.year <= 2019].copy()
    block = early.unit.astype(int)
    if not (block.map(cross.competition) == early.race).all():
        raise ValueError("Archive blocks changed")
    early["event"] = block.map(cross.event)
    early["rider_id"] = early.id
    old = (
        raw[raw.year >= 2017]
        .dropna(subset=FIELD)
        .drop_duplicates(FIELD)[FIELD + ["fullname"]]
        .rename(columns={"fullname": "rider"})
    )
    pages = pd.read_csv(
        inputs / "race_page_rider_results.csv.gz",
        usecols=[
            "season_year",
            "race_slug",
            "rider_slug",
            "rider_name",
            "result_status",
        ],
    )
    pages = pages[
        pages.season_year.between(2021, 2025)
        & pages.result_status.isin(["finished", "dnf", "otl", "dsq"])
    ]
    pages = pages.rename(
        columns=dict(
            season_year="year", race_slug="event", rider_slug="id", rider_name="rider"
        )
    )
    return old, early, pages.dropna(subset=FIELD).drop_duplicates(FIELD), cross


def build(root, inputs):
    ledger = pd.read_csv(
        root / "placements.csv.gz",
        usecols=["year", "race", "unit", "id", "rider", "current", "published", "cat"],
        low_memory=False,
    )
    old, early, pages, cross = historical(inputs, ledger)
    fc = pd.read_csv(ROOT / "data/rider_race_results_2026.csv")
    fc = fc[fc.finish_status.isin(["finished", "dnf", "oot", "dsq"])].copy()
    fc["rider"] = [
        str(n).removesuffix(" " + str(t)).strip()
        for n, t in zip(fc.rider_name, fc.team_name)
    ]
    fc["event"] = fc.race_id.astype(str)
    fc["id"] = "fc-" + fc.rider_id.astype(str)
    fields = pd.concat([old, pages, fc[FIELD + ["rider"]]], ignore_index=True)
    scores = rate_fields(rating_lookup(ledger, fields))
    late = pd.read_csv(root / "profile_placements.csv.gz")
    late["event"] = late.race
    late["rider_id"] = late.id
    mask = late.year.eq(2020)
    late.loc[mask, "event"] = late.loc[mask, "race"].map(BRIDGE).map(cross.event)
    links = unique_names(old[old.year == 2020]).set_index("name").id
    late.loc[mask, "id"] = (
        late.loc[mask, "id"]
        .replace(
            {
                "natnael-tesfatsion": "natnael-tesfazion",
                "johnatan-canaveral": "johnatan-canaveral-vargas",
            }
        )
        .map(name_token)
        .map(links)
    )
    fresh = latest()
    fresh["event"] = fresh.race_id.astype(str)
    fresh["rider_id"] = fresh.id
    source = root / "watchlist_2027.csv"
    watch = (
        pd.read_csv(source).dropna(subset=["rider_id"]).copy()
        if source.exists()
        else pd.DataFrame(
            {
                "rider_id": pd.Series(dtype=float),
                "points": pd.Series(dtype=float),
                "covered": pd.Series(dtype=float),
            }
        )
    )
    watch["id"] = "fc-" + watch.rider_id.astype(int).astype(str)
    # Calculate the covered-race contribution for every 2026 scorer, not just recruits.
    lookup = fresh[fresh.current > 0].merge(
        scores, on=FIELD, how="left", validate="m:1"
    )
    lookup["year"] += 1
    derived = aggregate(lookup.assign(rider_id=lookup.id), "current").reset_index()
    derived["fc_id"] = derived.rider_id.str.removeprefix("fc-").astype(int)
    derived = derived[["fc_id", "points", "rated", "delta"]]
    derived.to_csv(root / "field_scores_2026.csv", index=False, float_format="%.8f")
    watch = watch.merge(
        derived.rename(columns={"points": "fc_points"}),
        left_on="rider_id",
        right_on="fc_id",
        how="left",
        validate="1:1",
    )
    if not np.allclose(watch.covered, watch.fc_points.fillna(0)):
        raise ValueError("Watchlist match changed")
    watch["field_adjusted"] = watch.points + 0.5 * watch.delta.fillna(0)
    watch["coverage"] = watch.rated.fillna(0) / watch.points
    if source.exists():
        if (watch.coverage > 1 + 1e-6).any():
            raise ValueError("Rated points exceed season total")
        unmatched = pd.read_csv(source).loc[lambda x: x.rider_id.isna()]
        pd.concat([watch, unmatched], ignore_index=True).sort_values("rank").to_csv(
            root / "competition_watchlist_2027.csv", index=False
        )
    fresh = fresh[fresh.id.isin(watch.id)]
    cols = FIELD + ["race", "rider_id", "published", "current", "cat"]
    a = pd.concat([f[cols] for f in [early, late, fresh]], ignore_index=True)
    a = a[(a.current > 0) | (a.published > 0)].copy()
    a = a.merge(scores, on=FIELD, how="left", validate="m:1")
    a["year"] += 1
    moves = pd.read_csv(root / "published_sources.csv")[["year", "rider_id"]]
    moves = pd.concat([moves, pd.DataFrame({"year": 2027, "rider_id": watch.id})])
    a = a.merge(moves, on=["year", "rider_id"], validate="m:1")
    a.drop(columns="rating").to_csv(root / "opponent_audit.csv", index=False)
    return a, watch


def aggregate(a, scale):
    a = a.copy()
    a["points"] = a[scale].clip(lower=0).fillna(0)
    a["rated"] = a.points.where(a.strength10.notna(), 0)
    a["delta"] = a.points * a.strength10.fillna(0)
    a["depth"] = a.points * a.strength30.fillna(0)
    return a.groupby(["year", "rider_id"])[["points", "rated", "delta", "depth"]].sum()


def attach(d, totals):
    result = d.join(totals, on=["year", "rider_id"], validate="1:1")
    result[totals.columns] = result[totals.columns].fillna(0)
    if not np.allclose(result.points, result.prior):
        raise ValueError("Point reconciliation failed")
    return result


def evaluate(frame, target, label, scale, penalty=10):
    from uci_points_model.point_sources import FIELD_MODELS, walk_forward

    models = ("total", "class_mix", *FIELD_MODELS)
    t = walk_forward(frame, target, penalty, models=models)
    results = []
    for model in models:
        ae = (t[model] - t.actual).abs()
        gain = (t.total - t.actual).abs() - ae
        by = gain.groupby(t.year).agg(["sum", "size"])
        draws = np.random.default_rng(2027).integers(len(by), size=(20000, len(by)))
        lo, hi = np.percentile(
            by["sum"].values[draws].sum(1) / by["size"].values[draws].sum(1),
            [2.5, 97.5],
        )
        rho = (
            t.groupby("year")[[model, "actual"]]
            .rank()
            .groupby(t.year)
            .apply(lambda v: v[model].corr(v.actual))
            .mean()
        )
        results.append(
            dict(
                sample=label,
                scale=scale,
                penalty=penalty,
                n=len(t),
                model=model,
                mae=ae.mean(),
                rmse=np.sqrt((ae**2).mean()),
                rho=rho,
                gain=gain.mean(),
                low=lo,
                high=hi,
                wins=(by["sum"] > 0).sum(),
                seasons=len(by),
            )
        )
    return (
        results,
        t[["year", "rider_id", "prior", "rated", "delta", "actual", *models]],
    )


def report(root, a):
    results = []
    for scale in ["published", "current"]:
        d = attach(pd.read_csv(root / f"{scale}_sources.csv"), aggregate(a, scale))
        d.to_csv(root / f"{scale}_competition.csv", index=False)
        recent = d[d.year >= 2021].copy()
        original = "season_history" if scale == "published" else "source_history"
        base = pd.read_csv(root / f"{original}.csv")
        subset = recent if scale == "published" else d
        for col in [
            "prior",
            "year",
            "team_points" if scale == "published" else "common",
        ]:
            if not np.allclose(base[col], subset[col], equal_nan=True):
                raise ValueError("Roster mismatch")
        base[["rated", "delta", "depth"]] = subset[["rated", "delta", "depth"]].values
        base.to_csv(root / f"{original}.csv", index=False)
        cases = [
            ("season", recent, "team_points"),
            ("team_gain", recent, "team_added"),
            ("covered", recent, "common"),
            ("extended", d, "common"),
            ("no_seed_gap", d[d.year >= 2018], "common"),
            ("rated_only", recent[recent.rated > 0], "team_points"),
            (
                "high_coverage",
                recent[(recent.prior > 0) & (recent.rated >= 0.8 * recent.prior)],
                "team_points",
            ),
            ("no_clusters", recent[~recent.cluster], "team_points"),
            ("without_2021", recent[recent.year > 2021], "team_points"),
        ]
        for name, df, target in cases:
            for penalty in ([10, 1, 100] if name in ("season", "covered") else [10]):
                rows, pred = evaluate(df, target, name, scale, penalty)
                results.extend(rows)
                if penalty == 10:
                    pred.to_csv(
                        root / f"{scale}_{name}_field_predictions.csv", index=False
                    )
        # Simulate limited 2026 deployment coverage at prediction time only.
        narrow = a[a.cat.isin(["1.1", "2.1", "1.Pro", "2.Pro", "1.HC", "2.HC"])]
        reduced = aggregate(narrow, scale)
        for target in ["team_points", "common"]:
            models = ["total", "competition", "weighted"]
            data = recent.dropna(subset=[target])
            predictions = []
            for year in sorted(data.year.unique())[1:]:
                train = data[data.year < year]
                test = (
                    data[data.year == year]
                    .drop(columns=["rated", "delta", "depth"])
                    .join(reduced[["rated", "delta", "depth"]], on=["year", "rider_id"])
                    .copy()
                )
                test[["rated", "delta", "depth"]] = test[
                    ["rated", "delta", "depth"]
                ].fillna(0)
                test["actual"] = test[target]
                for model in models:
                    test[model] = forecast(train, test, model, target)
                predictions.append(
                    test[
                        [
                            "year",
                            "rider_id",
                            "prior",
                            "rated",
                            "delta",
                            "actual",
                            *models,
                        ]
                    ]
                )
            pd.concat(predictions).to_csv(
                root / f"{scale}_{target}_limited.csv", index=False
            )
    pd.DataFrame(results).to_csv(root / "competition_tests.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("analysis/recruitment"))
    parser.add_argument("--inputs", type=Path, default=Path("inputs"))
    args = parser.parse_args()
    a, watch = build(args.out, args.inputs)
    report(args.out, a)
