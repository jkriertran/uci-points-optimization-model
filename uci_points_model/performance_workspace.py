from pathlib import Path
import pandas as pd
import streamlit as st
from .performance_studies import load_studies


def render_performance_workspace():
    st.subheader("2026 Team Performance & Environment")
    st.caption("Observed net UCI points from collected .1 and .Pro races. This is retrospective analysis, not a team-strength forecast.")
    try:
        terrain, weather, coverage = load_studies()
    except FileNotFoundError:
        st.info("Validated performance and environment snapshots have not been published yet.")
        return
    except (ValueError, KeyError) as exc:
        st.error(f"Published data cannot be joined safely: {exc}")
        return
    a, b, c = st.columns(3)
    a.metric("Complete races used", coverage["complete_races"])
    b.metric("Professional teams", coverage["professional_teams"])
    c.metric("Races with known terrain", coverage["known_terrain_complete_races"])
    st.write(f"Weather coverage: {coverage['known_weather_complete_races']} complete races. "
             f"Excluded {coverage['excluded_partial_team_race_rows']} team-race rows from incomplete collections.")
    st.warning("Race selection and lineups affect points per start. Weather is a historical daily estimate at start/finish locations. Small samples and unknown terrain limit comparisons.")
    selected = st.selectbox("Team", sorted(terrain.professional_team_slug.unique()))
    st.dataframe(terrain[terrain.professional_team_slug.eq(selected)], hide_index=True)
    st.download_button("Download team and terrain study", terrain.to_csv(index=False), "team_terrain_yield.csv", "text/csv")
    with st.expander("Weather associations by race category and team class"):
        st.dataframe(weather, hide_index=True)
        st.download_button("Download weather study", weather.to_csv(index=False), "weather_yield.csv", "text/csv")
    with st.expander("Source datasets and collection status"):
        for name in ["professional_team_ranking_2026", "team_race_collection_status_2026", "race_environment_snapshot", "race_stage_environment_snapshot", "team_race_points_2026"]:
            path = Path("data") / f"{name}.csv"
            if path.exists():
                st.write(name.replace("_", " ").title())
                st.dataframe(pd.read_csv(path), hide_index=True)
                st.download_button("Download CSV", path.read_bytes(), path.name, "text/csv", key=name)
