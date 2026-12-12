"""Retrospective summaries; these are not preseason strength estimates."""
from pathlib import Path
import pandas as pd


def build_studies(teams: pd.DataFrame, environment: pd.DataFrame,
                  status: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    keys = ["race_id", "year"]
    joined = teams.merge(status[keys + ["collection_status"]], on=keys,
                         how="left", validate="many_to_one")
    fields = keys + ["parcours_class", "weather_confidence", "weather_precipitation_mm",
                     "weather_temperature_mean_c", "weather_wind_speed_mean_kph"]
    joined = joined.merge(environment[fields], on=keys, how="left", validate="many_to_one")
    joined["parcours_class"] = joined.parcours_class.fillna("unknown")
    complete = joined[joined.collection_status.eq("complete")].copy()
    # Denominator includes all observed teams, not only WT/PRT teams.
    totals = complete.groupby(keys).actual_points.transform("sum")
    complete["net_points_share"] = complete.actual_points.div(totals.where(totals > 0))
    complete["weather_band"] = "unknown"
    known = complete.weather_confidence.isin(["medium", "high"]) & complete.weather_precipitation_mm.notna()
    complete.loc[known, "weather_band"] = "dry"
    complete.loc[known & complete.weather_precipitation_mm.gt(0), "weather_band"] = "rain recorded"
    professional = complete[complete.professional_team_slug.notna()].copy()

    def summarize(columns):
        return professional.groupby(columns, dropna=False).agg(
            race_starts=("race_id", "size"), net_points=("actual_points", "sum"),
            mean_points_per_start=("actual_points", "mean"),
            median_points_per_start=("actual_points", "median"),
            mean_net_points_share=("net_points_share", "mean"),
        ).reset_index()

    terrain = summarize(["professional_team_slug", "professional_team_class", "category", "parcours_class"])
    weather = summarize(["professional_team_class", "category", "weather_band"])
    coverage = {
        "team_race_rows": len(teams), "race_editions": len(teams[keys].drop_duplicates()),
        "complete_races": len(complete[keys].drop_duplicates()),
        "excluded_partial_team_race_rows": len(joined) - len(complete),
        "professional_teams": int(professional.professional_team_slug.nunique()),
        "known_terrain_complete_races": len(complete.loc[complete.parcours_class.ne("unknown"), keys].drop_duplicates()),
        "known_weather_complete_races": len(complete.loc[known, keys].drop_duplicates()),
    }
    return terrain, weather, coverage


def load_studies(data_dir: str | Path = "data"):
    root = Path(data_dir)
    return build_studies(pd.read_csv(root / "team_race_points_2026.csv"),
                         pd.read_csv(root / "race_environment_snapshot.csv"),
                         pd.read_csv(root / "team_race_collection_status_2026.csv"))
