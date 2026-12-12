import pandas as pd
from uci_points_model.race_environment import (
    STAGE_ENVIRONMENT_COLUMNS, calculate_parcours_features,
    validate_stage_environment, FirecrawlRaceEnvironmentClient,
)


def test_empty_collection_is_invalid():
    assert not validate_stage_environment(pd.DataFrame(columns=STAGE_ENVIRONMENT_COLUMNS))['valid']


def test_unknown_difficulty_remains_missing():
    assert calculate_parcours_features({})['parcours_difficulty_score'] is None


def test_fallback_rejects_wrong_edition(monkeypatch):
    monkeypatch.setattr(FirecrawlRaceEnvironmentClient, 'search_urls',
                        lambda *a, **k: ['https://www.procyclingstats.com/race/alula-tour/2024/stage-1'])
    assert FirecrawlRaceEnvironmentClient(api_key='test').discover_procyclingstats_url('Alula Tour', 2026, '1') is None
