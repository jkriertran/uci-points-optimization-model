"""Optional roster scenarios for the race opportunity app."""

import pandas as pd
import streamlit as st
from .point_sources import CLASSES, forecast, walk_forward, with_fields
from .recruitment import DATA, BANDS, plan, band


def render_recruitment():
    st.header("Continental recruitment · 2027")
    st.write(
        "Choose up to three new riders for an existing roster. The objective is the expected increase in top-20 points from .1 and .Pro races over one season."
    )
    st.caption(
        "Men’s road results rescored under the October 2026 tables. Race coverage varies. Historical .HC is treated as .Pro. The top 20 here cover only these races. Official ranking totals will differ."
    )
    history = pd.read_csv(DATA / "source_history.csv").dropna(
        subset=["prior", "common"]
    )
    lookup = pd.read_csv(DATA / "field_scores_2026.csv")
    expand = st.checkbox("Include inferred promotions from 2017–2020")
    if not expand:
        history = history[history.evidence.eq("profile")]
    if st.checkbox("Exclude groups of 3+ moving between the same teams"):
        history = history[~history.cluster]
    with st.expander("Do stronger fields improve the forecast?"):
        st.caption(
            "Mean absolute error in first-year .1 and .Pro points. Each intake uses only earlier years. Lower is better. The outlier toggle below only applies to scenarios."
        )
        predictions = walk_forward(
            history,
            models=(
                "total",
                "class_mix",
                "weighted",
                "competition",
                "class_competition",
            ),
        )
        if not predictions.empty:
            labels = {
                "bands": "Prior bands",
                "total": "Total only",
                "weighted": "Field-weighted total",
                "class_mix": "Total + class",
                "competition": "Total + field strength",
                "class_competition": "Total + class + strength",
            }
            errors = predictions[list(labels)].sub(predictions.actual, axis=0).abs()
            scores = errors.groupby(predictions.year).mean().rename(columns=labels)
            scores.insert(0, "Riders", predictions.groupby("year").size())
            st.dataframe(scores.round(2))
            st.caption(
                f"Across {len(errors)} riders, total only averaged {errors.total.mean():.2f} points of error and the field-weighted total averaged {errors.weighted.mean():.2f}."
            )
        st.write(
            "The ten strongest known opponents are rated on previous-season results, excluding the rider. A rating of 100 points is neutral. Each opponent contributes (points − 100) / (points + 100). Delta sums race points times the average of those ten values. The fixed method adds half of delta to the total. Unrated points keep their original value."
        )
    if st.checkbox("Remove the highest gross scorer in each band"):
        history = history.drop(history.groupby("band").common.idxmax())
    st.subheader("What earlier recruits contributed")
    st.caption(
        "The default sample uses public team histories for 2021–2026. Eligibility is a proxy. Contract status and actual salaries are unknown."
    )
    stats = (
        history.groupby("band")
        .agg(
            Riders=("prior", "size"),
            Gross=("common", "mean"),
            Added=("increment", "mean"),
            Median=("increment", "median"),
            Positive=("increment", lambda v: v.gt(0).mean()),
        )
        .reindex(BANDS)
    )
    stats.index.name = "Prior points"
    st.dataframe(
        stats.style.format(
            {
                "Gross": "{:.1f}",
                "Added": "{:.1f}",
                "Median": "{:.1f}",
                "Positive": "{:.0%}",
            }
        )
    )
    st.caption(
        "Gross is the mean from covered races. Added and Median measure the loss if that rider leaves and the 21st rider counts. Positive is the share adding at least one point."
    )
    with st.expander("Forecast season-long team points for a rider"):
        st.caption(
            "This separate comparison uses published positive road awards in the prior year and team-attributed UCI points across the season. Team pages can omit championships. These predictions do not enter the .1 and .Pro roster calculation."
        )
        full = pd.read_csv(DATA / "season_history.csv")
        cols = st.columns(5)
        values = [
            c.number_input(
                label, min_value=0.0, value=value, step=1.0, key="season_" + k
            )
            for c, k, label, value in zip(
                cols,
                CLASSES,
                [".1", ".Pro / HC", ".2", "Championships", "Other"],
                [30.0, 20.0, 70.0, 25.0, 0.0],
            )
        ]
        row = pd.DataFrame([values], columns=CLASSES).assign(prior=sum(values))
        base = forecast(full, row, "total", "team_points")[0]
        mix = forecast(full, row, "class_mix", "team_points")[0]
        st.write(
            f"{sum(values):,.2f} prior points · Total only **{base:.1f}** · Total + class **{mix:.1f}**"
        )
        st.caption(
            "159 recruits, 2021–26. In 141 walk-forward tests, error averaged 70.65 points for total only and 71.79 for total plus class. This comparison uses all six seasons regardless of the roster filters."
        )
        st.caption(
            "Field-weighted error averaged 68.77. The same five riders led each annual shortlist under total and field-weighted scoring. The 2026 lookup covers only .1 and .Pro races."
        )
        field_id = st.number_input(
            "FirstCycling rider ID for 2026 (0 for manual input)", min_value=0, value=0
        )
        rated = delta = 0.0
        if field_id == 0:
            rated = st.number_input(
                "Prior points with rated opposition", min_value=0.0, value=0.0
            )
            delta = st.number_input(
                "Points × field strength, summed across races", value=0.0
            )
        try:
            context = with_fields(
                row.assign(fc_id=field_id, rated=rated, delta=delta), lookup
            )
            w = forecast(full, context, "weighted", "team_points")[0]
            l = forecast(full, context, "competition", "team_points")[0]
            st.write(
                f"Rated {context.rated.iloc[0]:.1f} of {sum(values):.1f} points · Field-weighted **{w:.1f}** · Learned adjustment **{l:.1f}**"
            )
            if context.rated.iloc[0] < 0.5 * sum(values):
                st.caption(
                    "Less than half of the points have field data. Compare against the total-only forecast."
                )
        except ValueError as exc:
            st.warning(str(exc))
        if sum(values) > full.prior.max():
            st.warning("This total is above the training range.")
    st.subheader("Roster and budget")
    rosters = pd.read_csv(DATA / "roster_2026.csv")
    team = st.selectbox("Starting roster", ["Custom"] + sorted(rosters.team.unique()))
    values = rosters.loc[rosters.team.eq(team), "common"].nlargest(20).tolist()
    values += [0.0] * (20 - len(values))
    with st.expander("Edit retained riders’ projected points"):
        st.caption(
            "Replace departing riders with zero or enter your own top 20 projections. Team presets use covered 2026 results only."
        )
        edited = st.data_editor(
            pd.DataFrame({"Points": values}),
            key="keep_" + team,
            column_config={
                "Points": st.column_config.NumberColumn(min_value=0.0, required=True)
            },
        )
    budget = st.number_input(
        "Annual budget for new riders (€)", min_value=0, value=80000, step=1000
    )
    slots = st.slider("Maximum signings", 1, 3, 2)
    st.subheader("Candidates")
    st.write(
        "Replace the examples with eligible Continental riders. Use prior-year road points across all supported events on the 2026 scale and your annual cost estimates in euros."
    )
    method = st.selectbox(
        "Forecast method",
        [
            "Historical bands",
            "Total only",
            "Total + race class (experimental)",
            "Field-weighted total",
            "Total + field strength (learned)",
            "Total + class + field strength",
        ],
    )
    model = {
        "Historical bands": "bands",
        "Total only": "total",
        "Total + race class (experimental)": "class_mix",
        "Field-weighted total": "weighted",
        "Total + field strength (learned)": "competition",
        "Total + class + field strength": "class_competition",
    }[method]
    by_field = model in ("weighted", "competition", "class_competition")
    by_class = model in ("class_mix", "class_competition")
    if by_field:
        st.caption(
            "Enter a FirstCycling ID for automatic .1 and .Pro ratings, with both manual columns set to zero. Or enter ID 0 with rated points and delta. Delta is the sum of each race’s points multiplied by field strength. The prior total must include rated points."
        )
        with st.expander("Find the FirstCycling ID for a rider"):
            raw = pd.read_csv(
                DATA.parent / "rider_race_results_2026.csv",
                usecols=["rider_id", "rider_name", "team_name"],
            )
            raw["rider"] = [
                str(n).removesuffix(" " + str(t)).strip()
                for n, t in zip(raw.rider_name, raw.team_name)
            ]
            names = raw.drop_duplicates("rider_id")[["rider_id", "rider"]]
            matches = lookup.merge(names, left_on="fc_id", right_on="rider_id")
            search = st.text_input("Search riders with covered points")
            st.dataframe(
                matches.loc[
                    matches.rider.str.contains(search, case=False, regex=False),
                    ["rider", "fc_id", "points", "rated", "delta"],
                ].round(2),
                hide_index=True,
            )

    if by_class:
        st.caption(
            "Split prior points across .1, .Pro (including HC), .2 (including U23), championships and other supported events. All five must sum to the prior total. Unknown breakdowns require a different method."
        )
    candidates = st.data_editor(
        pd.DataFrame(
            {
                **(
                    dict(
                        zip(
                            CLASSES,
                            [
                                [100.0, 30.0, 10.0],
                                [30.0, 20.0, 0.0],
                                [60.0, 70.0, 50.0],
                                [20.0, 25.0, 10.0],
                                [0.0, 0.0, 0.0],
                            ],
                        )
                    )
                    if by_class
                    else {}
                ),
                **(
                    {
                        "fc_id": [0, 0, 0],
                        "rated": [120.0, 80.0, 50.0],
                        "delta": [30.0, -20.0, 10.0],
                    }
                    if by_field
                    else {}
                ),
                "rider": ["Example A", "Example B", "Example C"],
                "prior": [210.0, 145.0, 70.0],
                "cost": [55000.0, 40000.0, 34000.0],
            }
        ),
        column_order=["rider", "prior", "cost"]
        + (CLASSES if by_class else [])
        + (["fc_id", "rated", "delta"] if by_field else []),
        num_rows="dynamic",
        hide_index=True,
        column_config={
            **{
                k: st.column_config.NumberColumn(label, min_value=0.0, required=True)
                for k, label in zip(
                    CLASSES, [".1", ".Pro / HC", ".2", "Championships", "Other"]
                )
                if by_class
            },
            **(
                {
                    "fc_id": st.column_config.NumberColumn(
                        "FC ID", min_value=0, step=1, required=True, default=0
                    ),
                    "rated": st.column_config.NumberColumn(
                        "Manual rated", min_value=0.0, required=True, default=0.0
                    ),
                    "delta": st.column_config.NumberColumn(
                        "Manual delta", required=True, default=0.0
                    ),
                }
                if by_field
                else {}
            ),
            "prior": st.column_config.NumberColumn(min_value=0.0, required=True),
            "cost": st.column_config.NumberColumn(min_value=1.0, required=True),
            "rider": st.column_config.TextColumn(required=True),
        },
    )
    st.caption(
        "Up to 75 candidates. Costs are illustrative. Each rider draws independently from the historical outcomes in his band. Continuous methods scale the points in each band to the forecast mean. Their zero rates and joint signing results are scenario assumptions. The optimizer recomputes the top 20 for every feasible combination and breaks ties by lower cost, then higher prior points."
    )
    if st.button("Optimize signings", type="primary"):
        try:
            if candidates.isna().any().any():
                raise ValueError("Complete every candidate row")
            if by_field:
                candidates = with_fields(candidates, lookup)
            result = plan(
                history,
                candidates,
                edited.Points.to_numpy(),
                budget,
                slots,
                model=model,
            )
        except ValueError as exc:
            st.error(str(exc))
            return
        if not result["riders"]:
            st.info("No affordable combination is projected to improve this roster.")
            return
        st.success(" + ".join(result["riders"]))
        st.caption(
            "Small samples can give extreme estimates. A historical zero does not rule out a future loss of form."
        )
        a, b, c = st.columns(3)
        a.metric("Expected additional points", f"{result['expected_added']:.1f}")
        b.metric("Annual cost", f"€{result['cost']:,.0f}")
        c.metric("No gain in sample", f"{result['zero_probability']:.1%}")
        st.caption(
            "These estimates assume the retained roster’s results stay fixed. They do not adjust for shared race assignments, support duties or injuries."
        )

        comparisons = []
        if model != "bands":
            estimates = pd.DataFrame(
                {
                    "Rider": candidates.rider,
                    "Total only": forecast(history, candidates, "total"),
                }
            )
            if by_class:
                estimates["Total + class"] = forecast(history, candidates, "class_mix")
                estimates["Change"] = (
                    estimates["Total + class"] - estimates["Total only"]
                )
            if by_field:
                estimates["Rated points"] = candidates.rated
                estimates["Field-weighted total"] = forecast(
                    history, candidates, "weighted"
                )
                estimates["Total + field strength"] = forecast(
                    history, candidates, "competition"
                )
                if by_class:
                    estimates["Total + class + strength"] = forecast(
                        history, candidates, model
                    )
                estimates["Change"] = (
                    forecast(history, candidates, model) - estimates["Total only"]
                )
                if (candidates.rated < 0.5 * candidates.prior).any():
                    st.caption(
                        "Some riders have under 50% field coverage. Compare their results against total only."
                    )
            st.subheader("Forecast before the roster cutoff")
            st.dataframe(estimates.round(1), hide_index=True)
            if (candidates.prior > history.prior.max()).any():
                st.warning(
                    "At least one prior score exceeds this sample’s range. Treat its forecast as an extrapolation."
                )
        for i, row in candidates.iterrows():
            one = plan(
                history,
                candidates.loc[[i]],
                edited.Points.to_numpy(),
                float(row.cost),
                1,
                model=model,
            )
            gain = one["expected_added"]
            bucket = band(row.prior)
            comparisons.append(
                {
                    "Rider": row.rider,
                    "Prior points": row.prior,
                    "Band": bucket,
                    "Comparables": int(history.band.eq(bucket).sum()),
                    "Cost (€)": row.cost,
                    "Added alone": round(gain, 1),
                    "€ per expected point": round(row.cost / gain, 1) if gain else None,
                    "Within budget": row.cost <= budget,
                }
            )
        st.subheader("Each candidate in isolation")
        st.dataframe(
            pd.DataFrame(comparisons).sort_values("Prior points", ascending=False),
            hide_index=True,
        )
        st.caption(
            "Adding these estimates together can overstate the gain when multiple signings compete for scoring places."
        )
