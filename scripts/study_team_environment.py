"""Rebuild descriptive studies from published checkpoints."""
import json
from pathlib import Path
from uci_points_model.performance_studies import load_studies


def main():
    terrain, weather, coverage = load_studies()
    out = Path("analysis/team_environment_2026")
    out.mkdir(parents=True, exist_ok=True)
    terrain.to_csv(out / "team_terrain_yield.csv", index=False)
    weather.to_csv(out / "weather_yield.csv", index=False)
    (out / "coverage.json").write_text(json.dumps(coverage, indent=2) + "\n")
    (out / "REPORT.md").write_text(
        "# 2026 Team Performance and Environment\n\n"
        + "\n".join(f"- {key}: {value}" for key, value in coverage.items())
        + "\n\nOnly complete race collections enter these summaries. All observed teams enter race-point share denominators. "
        "The population is the collected .1 and .Pro races, not the full WorldTour calendar. "
        "Net points retain negative source values. Unknown terrain/weather remains explicitly unknown.\n\n"
        "Team/category/terrain rows report starts, net points, mean and median yield, and mean race-point share. "
        "Weather rows compare race-day rain recorded versus dry by category and team class; "
        "they use historical start/finish daily estimates, not conditions experienced by each rider. "
        "These are descriptive associations, confounded by lineup, participation and race selection. "
        "They do not establish weather effects or predictive team strength. Small groups are unstable.\n\n"
        "The race-opportunity holdout study is rerun separately without adding post-race weather or end-of-season "
        "rankings as predictors. Historical lineups and pre-race strength remain necessary for a valid team forecast.\n"
    )
    print(json.dumps(coverage, indent=2))


if __name__ == "__main__":
    main()
