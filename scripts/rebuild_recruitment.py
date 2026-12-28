"""Rebuild men's road counterfactuals and promotion study from pinned inputs."""

import argparse
import json
from pathlib import Path
import re
import numpy as np
import pandas as pd

from uci_points_model.recruitment import category, score, key, DATA, ROOT, added

SHARED = {"1.1", "2.1", "1.Pro", "2.Pro", "1.HC", "2.HC"}


def export(frame, name):
    frame.to_csv(
        OUT / name,
        index=False,
        float_format="%.5f",
        compression={"method": "gzip", "mtime": 0} if name.endswith(".gz") else None,
    )


def apply_scale(a):
    a["current"] = [score(c, s, r) for c, s, r in zip(a.code, a.scope, a.place)]
    a["common"] = np.where(
        a.cat.isin(SHARED) & a.scope.isin(["race", "stage", "gc"]), a.current, np.nan
    )
    return a


def old_scope(cat, win, result):
    # Winner awards distinguish classifications in the archived UCI export.
    if pd.isna(win) or win <= 0:
        return "unresolved"
    if not cat.startswith("2."):
        return "race"
    if win >= 125 or (cat in ("2.2", "2.2U") and win >= 30):
        return "gc"
    if cat == "2.UWT":
        if win in (6, 8, 10, 20, 25):
            return "lead"
        if win in (120, 100) and ":" not in str(result):
            return "secondary"
        return "stage" if win in (40, 50, 60, 100, 120) else "unresolved"
    if win == {"2.1": 3, "2.Pro": 5, "2.HC": 5, "2.2": 1, "2.2U": 1}.get(cat):
        return "lead"
    if win == {"2.1": 14, "2.Pro": 20, "2.HC": 20, "2.2": 7, "2.2U": 5}.get(cat):
        return "stage"
    return "unresolved"


def early(src):
    a = pd.read_csv(src / "roads", sep=";", decimal=",", low_memory=False)
    a = a.loc[
        a.jr_u23_elite_masters.isin(["Elite", "Under 23"]) & a.year.between(2016, 2020)
    ].copy()
    a["cat"] = a.classification.str.split().str[0]
    a["id"] = a.fullname + "|" + a.country + "|" + a.age.astype(str)
    a["age"] = a.age + a.year - 2021
    a["block"] = (
        (a["rank"] == 1)
        | a.competition.ne(a.competition.shift())
        | a.year.ne(a.year.shift())
    ).cumsum()
    w = a.drop_duplicates("block").set_index("block")
    specs = {}
    for i, r in w.iterrows():
        win = r.points
        scope = old_scope(r["cat"], win, r.result)
        if r["rank"] != 1 or "Team" in r.discipline:
            scope = "unresolved"
        tt = r.discipline == "Individual Time Trial"
        u = r.jr_u23_elite_masters == "Under 23"
        nc = (
            "A"
            if win == (50 if tt else 100)
            else "B" if win == (25 if tt else 50) else None
        )
        if r.year < 2018:
            nc = (
                "A"
                if win == (30 if tt else 70)
                else "B" if win == (15 if tt else 30) else None
            )
        specs[i] = (category(r["cat"], r.competition, u, tt, nc), scope)
    a = a[
        [
            "year",
            "cat",
            "competition",
            "fullname",
            "id",
            "age",
            "team",
            "points",
            "rank",
            "block",
        ]
    ].join(
        pd.DataFrame.from_dict(specs, orient="index", columns=["code", "scope"]),
        on="block",
    )
    a = a.rename(
        columns={"rank": "place", "competition": "race", "points": "published"}
    )
    # Disallow multiple teams in a year from identifying a direct transfer.
    t = pd.read_csv(DATA / "historical_divisions.csv")
    a = a.merge(t, on=["year", "team"], how="left", validate="m:1")
    a.team = a.canonical.fillna(a.team)
    a.loc[a.team.notna() & a.division.isna(), "division"] = "CT proxy"
    starts = a.dropna(subset=["team", "id"]).drop_duplicates(
        ["year", "id", "team", "race"]
    )
    roster = starts.groupby(
        ["year", "id", "team", "division", "age"], as_index=False
    ).size()
    roster["single"] = ~roster.duplicated(["year", "id"], keep=False)
    z = a.loc[
        a.place.between(1, 60) & (a.scope != "unresolved") & a.code.notna()
    ].copy()
    z = apply_scale(z)
    z["rider"] = z.fullname
    z["unit"] = z.block
    audit = (
        a.groupby(["year", "cat", "scope"], dropna=False)
        .agg(rows=("id", "size"), original=("published", "sum"))
        .reset_index()
    )
    export(audit, "early_block_audit.csv")
    scores = z.groupby(["year", "id", "team"], as_index=False)[
        ["current", "common", "published"]
    ].sum()
    roster = roster.merge(scores, how="left", on=["year", "id", "team"]).fillna(
        {"common": 0, "current": 0, "published": 0}
    )
    first = roster[roster.division.isin(["PRT", "WT"])].groupby("id").year.min()
    p = roster[roster.division.eq("PRT")].copy()
    p["rider"] = p.id.str.split("|").str[0]
    p["first"] = p.id.map(first).eq(p.year)
    prev = roster[roster.single].copy()
    prev.year += 1
    m = p[p.single].merge(prev, on=["id", "year"], suffixes=("", "_prev"))
    m = m[m.age.between(18, 25) & m["first"] & m.division_prev.eq("CT proxy")].copy()
    # Rider-level history also includes national-team and unattached starts.
    totals = z.groupby(["year", "id"], as_index=False)[
        ["current", "common", "published"]
    ].sum()
    totals.year += 1
    m = m.merge(
        totals.rename(
            columns={
                "current": "prior",
                "common": "prior_common",
                "published": "reported_prior",
            }
        ),
        on=["year", "id"],
        how="left",
        validate="1:1",
    )
    m[["prior", "prior_common", "reported_prior"]] = m[
        ["prior", "prior_common", "reported_prior"]
    ].fillna(0)
    m["origin"] = m.team_prev
    m["evidence"] = "inferred"
    m["group"] = "CT"
    m["outcome"] = m.current
    m["reported_outcome"] = m.published
    m["prior_starts"] = m["size_prev"]
    m["rider_id"] = m.id
    return z, p, m


def road_pages(src):
    a = pd.read_csv(src / "race_page_rider_results.csv.gz", low_memory=False)
    a = (
        a[a.season_year.between(2021, 2025)]
        .rename(
            columns=dict(
                season_year="year",
                race_slug="race",
                rider_slug="id",
                team_slug="team",
                rider_name="rider",
                race_class="cat",
                uci_points="published",
                stage_number="unit",
                finish_position_num="place",
            )
        )
        .copy()
    )
    a["scope"] = a.result_scope.replace({"one_day": "race"})
    # These URLs show the last stage even on secondary/GC pages. Only the GC column gives overall rank.
    a = a[a.result_status.eq("finished") & a.scope.isin(["stage", "race", "gc"])].copy()
    missing_final = a[
        a.scope.eq("gc") & a.page_scope_text.str.contains("Final", na=False)
    ].copy()
    missing_final["scope"] = "stage"
    a.loc[a.scope.eq("gc"), "place"] = a.gc_position_num
    a.loc[a.scope.eq("gc"), "published"] = np.nan
    a["unit"] = a.unit.astype(object)
    a.loc[a.scope.eq("gc"), "unit"] = "GC"
    a = pd.concat([a, missing_final], ignore_index=True)
    a = a[
        ~(a.page_scope_text.str.contains("TTT", na=False) & a.scope.eq("stage"))
        & a.place.gt(0)
        & a.id.notna()
    ].copy()
    a.loc[a.scope.eq("race"), "unit"] = "race"
    idx = ["year", "race", "scope", "unit"]
    a = a.drop_duplicates(idx + ["id"])
    errors = a.groupby(idx, dropna=False).place.transform("min").ne(1) | a.duplicated(
        idx + ["place"], keep=False
    )
    a["reject"] = errors
    a["reject"] = a.groupby(idx, dropna=False).reject.transform("any")
    export(a[a.reject][idx].drop_duplicates(), "ambiguous_units.csv")
    a = a[~a.reject].copy()
    winners = a.groupby(["year", "race"]).published.transform("max")
    a["code"] = [
        category(
            c,
            s,
            bool(re.search("U23| MU |u23|[/-]mu", name + " " + s)),
            bool(re.search("ITT|itt", name + " " + s)),
            (
                "A"
                if w == (50 if re.search("ITT|itt", name + " " + s) else 100)
                else "B" if w in (25, 50) else None
            ),
        )
        for c, s, name, w in zip(a.cat, a.race, a.race_name, winners)
    ]
    return apply_scale(a)


def latest():
    a = pd.read_csv(ROOT / "data/rider_race_results_2026.csv").rename(
        columns=dict(
            race_name="race",
            category="cat",
            result_scope="scope",
            stage_id="unit",
            finish_order="place",
            uci_points="published",
            professional_team_slug="team",
        )
    )
    a = a[a.finish_status.eq("finished") & a.place.notna()].copy()
    a["rider"] = [
        str(n).removesuffix(" " + str(t)).strip()
        for n, t in zip(a.rider_name, a.team_name)
    ]
    a["id"] = a.rider_id.map(lambda x: "fc-" + str(x))
    a["code"] = [category(c, s) for c, s in zip(a.cat, a.race)]
    a = apply_scale(a)
    # Preserve negative adjustments separately. Do not add signed totals to placement points.
    a["penalty"] = a.published.clip(upper=0)
    return a


COLS = [
    "year",
    "race",
    "unit",
    "scope",
    "cat",
    "code",
    "place",
    "id",
    "rider",
    "team",
    "published",
    "current",
    "common",
]


def profile_scope(unit):
    if re.fullmatch(r"stage-[0-9]+[ab]?|prologue", unit):
        return "stage"
    return {
        "gc": "gc",
        "result": "race",
        "points": "secondary",
        "kom": "secondary",
    }.get(unit, "unknown")


def profile_results(src):
    rows = []
    for name, lines in json.loads((src / "res.json").read_text()).items():
        rider, y = name.rsplit("-", 1)
        cats = {}
        for line in lines:
            fields = [x.strip() for x in line.split("|")]
            link = re.search(r"\(@([^/]+)/(\d{4})/([^)]*)\)", line)
            if not link or link[2] != y or len(fields) < 9:
                continue
            race, unit = link[1], link[3].split("/")[0]
            typ = re.search(r"\((\d\.[A-Za-z0-9]+|NC|CC|WC|Olympics|JC)\)\]", line)
            if typ:
                cats[race] = typ[1]
            if not fields[2].isdigit():
                continue
            cat = cats.get(race, "?")
            pos = int(fields[2])
            pub = pd.to_numeric(fields[8], errors="coerce")
            scope = profile_scope(unit)
            tt = bool(re.search("itt|ITT|Time Trial", fields[5]))
            u = bool(re.search(" MU |u23|U23|-mu/", fields[5]))
            # Where the category is missing, use the published national award
            # only if it identifies a unique A or B payout.
            nc = None
            if cat == "NC" and not u:
                matches = [
                    v
                    for v in ["A", "B"]
                    if score(category(cat, race, u, tt, v), scope, pos) == pub
                ]
                if len(matches) == 1:
                    nc = matches[0]
            code = category(cat, race, u, tt, nc)
            if re.search("TTT|mixed-relay|team-time-trial", fields[5], re.I):
                code = None
            rows.append([int(y), rider, race, unit, scope, cat, code, pos, pub])
    a = pd.DataFrame(
        rows, columns="year id race unit scope cat code place published".split()
    )
    a = apply_scale(a.drop_duplicates(["year", "id", "race", "unit"]).copy())
    export(a, "profile_placements.csv.gz")
    return a.groupby(["year", "id"], as_index=False).agg(
        prior=("current", lambda s: s.sum(min_count=1)),
        prior_common=("common", "sum"),
        prior_starts=("race", "nunique"),
        reported_prior=("published", "sum"),
        unsupported=("current", lambda s: s.isna().sum()),
    )


def screen(src):
    profiles = json.loads((src / "profiles.json").read_text())
    x = pd.read_csv(src / "rider_transfer_context_enriched.csv")
    x["age"] = x.year_to - pd.to_datetime(x.date_of_birth).dt.year

    def check(r):
        if r.team_from_class in ("WT", "PRT"):
            return "pro transfer"
        if r.team_from_class != "CT" or not 18 <= r.age <= 25:
            return "other"
        h = profiles.get(r.rider_slug, [])
        if not h:
            return "unverified"
        full = [
            s for s in h if re.search(r"\((WT|PRT|PCT)\)", s) and "trainee" not in s
        ]
        dest = next((s for s in full if s.startswith(r.team_to_slug + ")")), None)
        if not dest:
            return "trainee or absent"
        if any(int(s.split(")")[0][-4:]) < r.year_to for s in full):
            return "prior pro"
        if not any(s.startswith(r.team_from_slug + ") (CT)") for s in h):
            return "CT unverified"
        if "as from" in dest:
            return "midyear"
        return "profile"

    x["evidence"] = x.apply(check, axis=1)
    export(
        x[
            [
                "year_to",
                "rider_slug",
                "team_to_slug",
                "team_from_class",
                "age",
                "evidence",
                "profile_source_url",
            ]
        ],
        "transfer_screen.csv",
    )
    return x


def late(src, a, f):
    # Only team-attributed results go into the common-basket roster totals.
    panel = pd.read_csv(src / "historical_proteam_rider_panel.csv").rename(
        columns=dict(
            season_year="year",
            team_slug="team",
            rider_slug="id",
            rider_name="rider",
            uci_points="reported_outcome",
        )
    )
    panel.loc[panel.year.eq(2026), "reported_outcome"] = np.nan
    panel["norm"] = panel.rider.map(key)
    p = (
        a[a.cat.isin(SHARED)]
        .groupby(["year", "team", "id"], as_index=False)
        .agg(common=("common", "sum"), starts=("race", "nunique"))
    )
    f = f[f.professional_team_class.eq("PRT")].copy()
    f.team += "-2026"
    f["norm"] = f.rider.map(key).replace(
        {
            "lopezdesanromanian": "lopezian",
            "feldmannkarsten": "feldmannkarstenlarsen",
            "dunbaredward": "dunbareddie",
            "bartawilliam": "bartawill",
        }
    )
    # Map FirstCycling IDs only on exact normalized name and destination.
    lut = panel[panel.year.eq(2026)][["team", "norm", "id"]]
    f = f.drop(columns="id").merge(lut, how="left", on=["team", "norm"], validate="m:1")
    matched = f.groupby(["team", "rider_id"]).id
    if matched.nunique().gt(1).any():
        raise ValueError("Ambiguous team and rider identifier")
    f["id"] = matched.transform("first")
    export(
        f[f.id.isna()].groupby(["team", "rider"], as_index=False).common.sum(),
        "unmatched_2026.csv",
    )
    f["id"] = f.id.fillna("fc-" + f.rider_id.astype(str))
    p = pd.concat(
        [
            p,
            f.groupby(["year", "team", "id"], as_index=False).agg(
                common=("common", "sum"), starts=("race", "nunique")
            ),
        ]
    )
    p = p[p.team.isin(panel.team)]
    roster = panel.merge(p, how="outer", on=["year", "team", "id"], validate="1:1")
    x = screen(src)
    x = x[x.evidence.isin(["profile", "pro transfer"])].rename(
        columns=dict(
            rider_slug="id",
            team_to_slug="team",
            team_from="origin",
            year_to="year",
            rider_name="rider",
        )
    )
    x = x.merge(
        roster[["year", "team", "id", "reported_outcome", "common", "starts"]],
        on=["year", "team", "id"],
        validate="1:1",
    )
    prior = profile_results(src)
    export(
        prior.rename(
            columns={
                "prior": "reconstructed",
                "prior_common": "common",
                "reported_prior": "reported",
                "prior_starts": "events",
            }
        ),
        "profile_seasons.csv",
    )
    prior.year += 1
    x = x.merge(prior, how="left", on=["year", "id"], validate="m:1")
    x["group"] = np.where(x.evidence.eq("profile"), "CT", "Pro")
    x["rider_id"] = x.id
    x["outcome"] = x.reported_outcome
    x["norm"] = x.rider.map(key)
    official = (
        pd.read_csv(ROOT / "data/professional_team_ranking_2026.csv")
        .query("team_class=='PRT'")
        .copy()
    )
    official["norm"] = official.rider_name.map(key).replace(
        {
            "maciasestradacesar": "maciascesar",
            "lastramartinezjonathan": "lastrajonathan",
            "gaviriarendonfernando": "gaviriafernando",
            "parracuerdajosefelix": "parrajosefelix",
            "dunbaredward": "dunbareddie",
            "bartawilliam": "bartawill",
            "harperchristopher": "harperchris",
            "poelswouter": "poelswout",
            "lopezdesanromanian": "lopezian",
        }
    )
    official["team"] = (
        official.team_slug.replace(
            {
                "bardiani-csf": "bardiani-csf-7-saber",
                "toscana-nippo-rali": "solution-tech-nippo-rali",
            }
        )
        + "-2026"
    )
    assert not set(official.team) - set(panel.team)
    export(
        official[["team", "rider_name", "points_counted", "source_url"]],
        "counted_2026.csv",
    )
    x = x.merge(
        official[["team", "norm", "points_counted"]],
        how="left",
        on=["team", "norm"],
        validate="m:1",
    )
    x.loc[x.year.eq(2026), "reported_outcome"] = x.points_counted
    x.loc[x.year.eq(2026), "outcome"] = x.points_counted
    return roster, x, official


def cutoff(s, n):
    return s.nlargest(n).iloc[-1] if s.count() >= n else 0.0


def backtest(src, p, m, r, x, o):
    # The at-risk roster is held fixed. Credit a single recruit only above reserve #21.
    roster = pd.concat([p, r], ignore_index=True)
    roster["reserve"] = roster.groupby(["year", "team"]).common.transform(
        lambda s: cutoff(s, 21)
    )
    roster["increment"] = added(roster.common, roster.reserve)
    by = ["year", "team", "id"]
    export(
        roster[by + ["rider", "common", "reserve", "increment", "reported_outcome"]],
        "rosters.csv",
    )
    base = pd.concat([m, x], ignore_index=True)
    base = base.merge(
        roster[by + ["reserve", "increment"]], on=by, how="left", validate="1:1"
    )
    # Non-counted 2026 riders have an unknown total. They have zero counted contribution.
    cut = r[r.year < 2026].groupby("team").reported_outcome.agg(lambda s: cutoff(s, 21))
    lo = o.groupby("team").points_counted.agg(lambda s: cutoff(s, 20))
    base["reported_added_low"] = added(
        base.reported_outcome, base.team.map(pd.concat([cut, lo]))
    )
    ix = base.year.eq(2026)
    base.loc[ix, "reported_added_low"] = base.loc[ix, "reported_added_low"].fillna(0)
    base["reported_added_high"] = base.reported_added_low
    base.loc[ix, "reported_added_high"] = base.loc[ix, "reported_outcome"].fillna(0)
    base.loc[base.year < 2021, ["reported_added_low", "reported_added_high"]] = np.nan
    # Mark probable wholesale team upgrades so these can be removed in a sensitivity test.
    base["cluster"] = (
        base.groupby(["year", "origin", "team"]).id.transform("size").ge(3)
    )
    links = pd.read_csv(src / "transition_continuity_links.csv").dropna(
        subset=["prior_team_slug"]
    )
    nxt = dict(zip(links.prior_team_slug, links.next_team_slug))
    nxt.update(
        {
            s: s[:-4] + "2026"
            for s in r.team.unique()
            if s.endswith("2025") and s[:-4] + "2026" in set(r.team)
        }
    )
    nxt.update(
        {
            "vf-group-bardiani-csf-faizane-2025": "bardiani-csf-7-saber-2026",
            "team-solution-tech-vini-fantini-2025": "solution-tech-nippo-rali-2026",
            "unibet-tietema-rockets-2025": "unibet-rose-rockets-2026",
            "q365-pro-cycling-team-2025": "pinarello-q365-pro-cycling-team-2026",
        }
    )
    base["follow_team"] = base.team.map(nxt)
    base.loc[base.year < 2020, "follow_team"] = base.team
    base["follow_year"] = base.year + 1
    base = base.merge(
        roster[by + ["increment"]].rename(
            columns={"team": "follow_team", "year": "follow_year", "increment": "year2"}
        ),
        on=["follow_year", "follow_team", "id"],
        how="left",
        validate="m:1",
    )
    base["two_year"] = base.increment + base.year2
    # Pro transfers are comparators only, never assigned a neo-pro salary by the model.
    base.loc[
        base.group.eq("Pro"),
        ["prior", "reported_prior", "prior_common", "prior_starts"],
    ] = np.nan
    columns = "year rider rider_id age origin team group evidence cluster prior reported_prior prior_common prior_starts common reserve increment follow_team year2 two_year reported_outcome reported_added_low reported_added_high".split()
    b = base[columns].sort_values(["year", "group", "rider"]).copy()
    b["band"] = pd.cut(
        b.prior,
        [-np.inf, 50, 100, 200, np.inf],
        right=False,
        labels=["<50", "50–99", "100–199", "200+"],
    )
    b["hit"] = b.increment.gt(0).where(b.increment.notna())
    # No same-year team information is available at selection time.
    for year in range(2018, 2027):
        train = b[b.year.lt(year) & b.group.eq("CT") & b.increment.notna()]
        test = b.year.eq(year) & b.group.eq("CT")
        b.loc[test, "baseline"] = train.increment.mean()
        means = train.groupby("band", observed=True).increment.mean()
        b.loc[test, "forecast"] = (
            b.loc[test, "band"].map(means).astype(float).fillna(train.increment.mean())
        )
    b["gross_forecast"] = np.nan
    b["gross_baseline"] = np.nan
    for year in range(2018, 2027):
        train = b[b.year.lt(year) & b.group.eq("CT") & b.common.notna()]
        test = b.year.eq(year) & b.group.eq("CT")
        b.loc[test, "gross_baseline"] = train.common.mean()
        means = train.groupby("band", observed=True).common.mean()
        b.loc[test, "gross_forecast"] = (
            b.loc[test, "band"].map(means).astype(float).fillna(train.common.mean())
        )
    export(b, "transfers.csv")
    ct = b[b.group.eq("CT")].copy()
    ct["hit"] = ct.hit.astype(float)
    ct["error"] = (ct.forecast - ct.increment).abs()
    ct["benchmark_error"] = (ct.baseline - ct.increment).abs()
    ct["gross_error"] = (ct.gross_forecast - ct.common).abs()
    ct["gross_benchmark_error"] = (ct.gross_baseline - ct.common).abs()
    for group, name in [(["year"], "years"), (["evidence", "band"], "bands")]:
        summary = ct.groupby(group, observed=True).agg(
            screened=("rider", "size"),
            observed=("increment", "count"),
            mean_added=("increment", "mean"),
            median_added=("increment", "median"),
            positive_share=("hit", "mean"),
            paired=("two_year", "count"),
            two_year_mean=("two_year", "mean"),
            forecast_mae=("error", "mean"),
            baseline_mae=("benchmark_error", "mean"),
            gross_mae=("gross_error", "mean"),
            gross_baseline_mae=("gross_benchmark_error", "mean"),
        )
        export(summary.reset_index(), name + ".csv")
    export(
        ct[
            [
                "year",
                "evidence",
                "prior",
                "common",
                "increment",
                "year2",
                "cluster",
                "band",
                "baseline",
                "forecast",
            ]
        ],
        "history.csv",
    )
    export(
        roster[roster.year.eq(2026) & roster.common.gt(0)][
            ["team", "common"]
        ].sort_values(["team", "common"]),
        "roster_2026.csv",
    )
    decisions = []
    for y, g in ct[ct.forecast.notna() & ct.increment.notna()].groupby("year"):
        # Expected outcome over all ties. No result-dependent sorting.
        top = g[g.gross_forecast.eq(g.gross_forecast.max())]
        decisions.append(
            dict(
                year=y,
                choices=len(g),
                top_band=top.band.iloc[0],
                tied=len(top),
                top_mean=top.increment.mean(),
                random_mean=g.increment.mean(),
                reported_leader_mean=g[
                    g.reported_prior.eq(g.reported_prior.max())
                ].increment.mean(),
                prior_leader_mean=g[g.prior.eq(g.prior.max())].increment.mean(),
            )
        )
    export(pd.DataFrame(decisions), "selection.csv")
    # Validate the default planner on the higher-confidence subsample alone.
    subset = ct[ct.evidence.eq("profile") & ct.common.notna()]
    rows = []
    for y in range(2022, 2027):
        old = subset[subset.year < y]
        new = subset[subset.year.eq(y)]
        historical = old.groupby("band", observed=True).common.mean()
        pred = new.band.map(historical).astype(float).fillna(old.common.mean())
        rows.append(
            dict(
                year=y,
                n=len(new),
                gross_mae=(pred - new.common).abs().mean(),
                baseline_mae=(old.common.mean() - new.common).abs().mean(),
                best_band_added=new.loc[pred.eq(pred.max()), "increment"].mean(),
                prior_leader_added=new.loc[
                    new.prior.eq(new.prior.max()), "increment"
                ].mean(),
                average_added=new.increment.mean(),
            )
        )
    export(pd.DataFrame(rows), "profile_validation.csv")
    samples = []
    for label, s in [
        ("all", ct),
        ("profile", ct[ct.evidence.eq("profile")]),
        ("no_clusters", ct[~ct.cluster]),
        ("without_2020", ct[ct.year.ne(2020)]),
        ("pro_transfers", b[b.group.eq("Pro")]),
    ]:
        for threshold in ([0] if label == "pro_transfers" else [0, 100, 200]):
            g = s if threshold == 0 else s[s.prior.ge(threshold)]
            g = g.dropna(subset=["increment"])
            samples.append(
                dict(
                    sample=label,
                    minimum_prior=threshold,
                    observed=len(g),
                    positive=g.increment.gt(0).sum(),
                    mean=g.increment.mean(),
                    median=g.increment.median(),
                    excluding_best=g.increment.sort_values().iloc[:-1].mean(),
                    mean_reported_low=g.reported_added_low.mean(),
                    mean_reported_high=g.reported_added_high.mean(),
                    paired=g.two_year.count(),
                    paired_mean=g.two_year.mean(),
                )
            )
    export(pd.DataFrame(samples), "sensitivity.csv")
    print(pd.read_csv(OUT / "years.csv").to_string(index=False))
    print(pd.read_csv(OUT / "bands.csv").iloc[:, :7].to_string(index=False))


def run(src):
    OUT.mkdir(exist_ok=True, parents=True)
    z, p, m = early(src)
    a = road_pages(src)
    f = latest()
    assert not f.duplicated(["race_id", "unit", "scope", "id"]).any()
    assert (
        f.loc[f.published.ge(0), "published"]
        .eq(f.loc[f.published.ge(0), "current"])
        .all()
    )
    z["penalty"] = np.nan
    a["penalty"] = a.published.clip(upper=0)
    merged = pd.concat([d[COLS + ["penalty"]] for d in (z, a, f)], ignore_index=True)
    export(merged, "placements.csv.gz")
    export(
        merged[merged.common.notna()]
        .groupby("year")
        .agg(
            races=("race", "nunique"),
            points=("common", "sum"),
            placements=("common", "size"),
        )
        .reset_index(),
        "common_coverage.csv",
    )
    export(
        merged.groupby(["year", "cat", "scope"], dropna=False)
        .agg(
            rows=("id", "size"),
            scored=("current", "count"),
            current=("current", "sum"),
            recorded=("published", "sum"),
            signed_negative=("penalty", "sum"),
        )
        .reset_index(),
        "coverage.csv",
    )
    export(
        merged.dropna(subset=["id"])
        .groupby(["year", "id"])
        .agg(
            rider=("rider", "first"),
            reconstructed=("current", lambda s: s.sum(min_count=1)),
            common=("common", lambda s: s.sum(min_count=1)),
            signed_negative=("penalty", "sum"),
        )
        .reset_index(),
        "riders.csv.gz",
    )
    r, x, o = late(src, a, f)
    backtest(src, p, m, r, x, o)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--out", type=Path, default=Path("analysis/recruitment"))
    args = parser.parse_args()
    OUT = args.out
    run(args.inputs)
