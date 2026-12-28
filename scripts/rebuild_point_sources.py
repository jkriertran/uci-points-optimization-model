from pathlib import Path
import numpy as np
import pandas as pd
from uci_points_model.point_sources import (
    CLASSES,
    TYPES,
    MODELS,
    validate_sources,
    walk_forward,
)
from uci_points_model.recruitment import band


def prepare(root):
    moves = (
        pd.read_csv(root / "transfers.csv").query("group=='CT'").reset_index(drop=True)
    )
    keys = ["year", "rider_id"]
    wanted = ["year", "id", "cat", "scope", "current", "published"]
    early = pd.read_csv(root / "placements.csv.gz", usecols=wanted).query("year<2020")
    late = pd.read_csv(root / "profile_placements.csv.gz", usecols=wanted).query(
        "year>=2020"
    )
    f = pd.concat([early, late], ignore_index=True).rename(columns={"id": "rider_id"})
    f.year += 1
    f = f.merge(moves[keys], on=keys, validate="m:1")
    f["class"] = np.select(
        [
            f.cat.isin(x)
            for x in [
                ["1.1", "2.1"],
                ["1.Pro", "2.Pro", "1.HC", "2.HC"],
                ["1.2", "2.2", "1.2U", "2.2U"],
                ["CN", "CM", "NC", "CC", "WC", "Olympics", "JO"],
            ]
        ],
        CLASSES[:-1],
        default="other",
    )
    f["format"] = f.scope.map({"race": "one_day", "stage": "stage", "gc": "gc"}).fillna(
        "misc"
    )
    for scale, ref in [("current", "prior"), ("published", "reported_prior")]:
        d = moves.copy()
        f["pts"] = f[scale].clip(lower=0)
        for key, cols in [("class", CLASSES), ("format", TYPES)]:
            wide = (
                f.groupby(keys + [key])
                .pts.sum()
                .unstack(fill_value=0)
                .reindex(columns=cols, fill_value=0)
            )
            d = d.join(wide, on=keys, validate="1:1")
            d[cols] = d[cols].fillna(0)
        d["adjustment"] = (
            f[scale]
            .clip(upper=0)
            .groupby([f.year, f.rider_id])
            .sum()
            .reindex(pd.MultiIndex.from_frame(d[keys]))
            .fillna(0)
            .values
        )
        d["prior"] = d[CLASSES].sum(axis=1)
        if not np.allclose(d.prior + d.adjustment, moves[ref]):
            raise ValueError("Prior scores did not reconcile")
        d["band"] = d.prior.map(band)
        validate_sources(d, TYPES)
        yield scale, d


def summarize(t, label, scale, penalty):
    results = []
    for model in ["bands", *MODELS]:
        error = t[model] - t.actual
        gain = (t.total - t.actual).abs() - error.abs()
        annual = gain.groupby(t.year).agg(["sum", "size"])
        # Preserve entire intake cohorts, including same-team promotions.
        rng = np.random.default_rng(2027)
        samples = rng.integers(0, len(annual), (20000, len(annual)))
        delta = annual["sum"].to_numpy()[samples].sum(1) / annual["size"].to_numpy()[
            samples
        ].sum(1)
        lo, hi = np.quantile(delta, [0.025, 0.975])
        ranks = t.groupby("year")[[model, "actual"]].rank()
        rho = ranks.groupby(t.year).apply(lambda g: g[model].corr(g.actual)).mean()
        results.append(
            dict(
                study=label,
                scale=scale,
                penalty=penalty,
                model=model,
                n=len(t),
                mae=error.abs().mean(),
                rmse=np.sqrt((error**2).mean()),
                mean_rho=rho,
                gain=gain.mean(),
                low=lo,
                high=hi,
                years_better=(annual["sum"] > 0).sum(),
                years=len(annual),
            )
        )
    return results


def run(root, team_file=None):
    metrics = []
    for scale, d in prepare(root):
        if team_file:
            pts = pd.read_csv(team_file)
            d = d.merge(pts, on="rider_id", how="left", validate="1:1")
            ix = d.year.eq(2026)
            if (
                d.loc[ix, "team_points"].isna().any()
                or not (
                    d.loc[ix, "team_url"].str.split("/").str[4] == d.loc[ix, "team"]
                ).all()
            ):
                raise ValueError("Incomplete team match")
            d.loc[d.year.between(2021, 2025), "team_points"] = d.reported_outcome
            d.loc[d.year.between(2021, 2025), "team_added"] = d.reported_added_low
            d.loc[ix, "team_added"] = (d.team_points - d.team_reserve).clip(lower=0)
        d.to_csv(root / f"{scale}_sources.csv", index=False)
        if scale == "published" and team_file:
            recent = d.loc[
                d.year >= 2021,
                [
                    "year",
                    "prior",
                    "band",
                    *CLASSES,
                    *TYPES,
                    "team_points",
                    "team_added",
                ],
            ]
            recent.to_csv(root / "season_history.csv", index=False)
        if scale == "current":
            h = pd.read_csv(root / "history.csv")
            for k in ["prior", "year", "common", "increment"]:
                if not np.allclose(h[k], d[k], equal_nan=True):
                    raise ValueError("History order mismatch")
            h[CLASSES + TYPES] = d[CLASSES + TYPES]
            h.to_csv(root / "source_history.csv", index=False)
        recent = d[d.year >= 2021]
        studies = [
            ("all", d, "common"),
            ("added", d, "increment"),
            ("recent", recent, "common"),
            ("noncluster", d[~d.cluster], "common"),
            ("pre2026", recent[recent.year < 2026], "reported_outcome"),
            ("exclude2020", d[~d.year.isin([2020, 2021])], "common"),
        ]
        if team_file:
            studies.extend(
                [
                    ("season", recent, "team_points"),
                    ("season_added", recent, "team_added"),
                ]
            )
        for label, subset, target in studies:
            for penalty in (
                [10, 1, 100] if label in ["all", "recent", "season"] else [10]
            ):
                t = walk_forward(subset, target, penalty)
                metrics.extend(summarize(t, label, scale, penalty))
                if penalty == 10:
                    t[["year", "rider_id", "actual", "bands", *MODELS]].to_csv(
                        root / f"{scale}_{label}_predictions.csv", index=False
                    )
    pd.DataFrame(metrics).to_csv(root / "source_tests.csv", index=False)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("analysis/recruitment"))
    parser.add_argument(
        "--team-file", type=Path, help="Optional season-ending 2026 team points CSV"
    )
    args = parser.parse_args()
    run(args.out, args.team_file)
