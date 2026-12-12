import pandas as pd
import pytest
from uci_points_model.performance_studies import build_studies


def test_studies_exclude_partial_races_keep_unknown_and_signed_points():
    teams = pd.DataFrame([
        [1, 2026, 'a', 'WT', '1.1', -5],
        [1, 2026, None, None, '1.1', 105],
        [2, 2026, 'a', 'WT', '1.1', 1000],
    ], columns=['race_id', 'year', 'professional_team_slug', 'professional_team_class', 'category', 'actual_points'])
    status = pd.DataFrame([[1, 2026, 'complete'], [2, 2026, 'partial']],
                          columns=['race_id', 'year', 'collection_status'])
    environment = pd.DataFrame([[1, 2026, None, 'missing', 0, None, None]],
        columns=['race_id', 'year', 'parcours_class', 'weather_confidence', 'weather_precipitation_mm',
                 'weather_temperature_mean_c', 'weather_wind_speed_mean_kph'])
    terrain, weather, report = build_studies(teams, environment, status)
    assert terrain.iloc[0].net_points == -5
    assert terrain.iloc[0].mean_net_points_share == -.05
    assert terrain.iloc[0].parcours_class == 'unknown'
    assert weather.iloc[0].weather_band == 'unknown'
    assert report['excluded_partial_team_race_rows'] == 1
    assert report['known_weather_complete_races'] == 0
    with pytest.raises(pd.errors.MergeError):
        build_studies(teams, pd.concat([environment, environment]), status)
