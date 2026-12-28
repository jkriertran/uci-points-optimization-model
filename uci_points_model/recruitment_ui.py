"""Optional roster scenarios for the race opportunity app."""

import pandas as pd
import streamlit as st
from .recruitment import DATA, BANDS, plan, band


def render_recruitment():
    st.header("Continental recruitment · 2027")
    st.write(
        "Choose up to three new riders for an existing roster. The objective is the expected increase in top-20 points from .1 and .Pro races over one season."
    )
    st.caption(
        "Men’s road results rescored under the October 2026 tables. Race coverage varies. Historical .HC is treated as .Pro. The top 20 here cover only these races. Official ranking totals will differ."
    )
    history = pd.read_csv(DATA / "history.csv").dropna(subset=["prior", "common"])
    expand = st.checkbox("Include inferred promotions from 2017–2020")
    if not expand:
        history = history[history.evidence.eq("profile")]
    if st.checkbox("Exclude groups of 3+ moving between the same teams"):
        history = history[~history.cluster]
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
    candidates = st.data_editor(
        pd.DataFrame(
            {
                "rider": ["Example A", "Example B", "Example C"],
                "prior": [210.0, 145.0, 70.0],
                "cost": [55000.0, 40000.0, 34000.0],
            }
        ),
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "prior": st.column_config.NumberColumn(min_value=0.0, required=True),
            "cost": st.column_config.NumberColumn(min_value=1.0, required=True),
            "rider": st.column_config.TextColumn(required=True),
        },
    )
    st.caption(
        "Up to 15 candidates. Costs are illustrative. Each rider draws independently from the historical outcomes in his band. Riders in one band have the same estimated ability. The optimizer recomputes the top 20 for every feasible combination and breaks ties by lower cost, then higher prior points."
    )
    if st.button("Optimize signings", type="primary"):
        try:
            if candidates.isna().any().any():
                raise ValueError("Complete every candidate row")
            result = plan(history, candidates, edited.Points.to_numpy(), budget, slots)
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
        for i, row in candidates.iterrows():
            one = plan(
                history,
                candidates.loc[[i]],
                edited.Points.to_numpy(),
                float(row.cost),
                1,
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
            "Use prior points to distinguish riders in the same band. Adding these estimates together can overstate the gain when multiple signings compete for scoring places."
        )
