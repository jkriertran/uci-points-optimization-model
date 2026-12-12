import numpy as np
import pandas as pd
from scripts import test_next_season_teams as study


def test_temporal_evaluation_never_trains_on_test_outcomes(tmp_path, monkeypatch):
    rng = np.random.default_rng(1)
    rows = []
    for year in range(2019, 2026):
        for team in range(6):
            rows.append(dict(year=year, outcome_year=year+1, team_id=team, team_name=str(team),
                current_rank=team+1, log_points_share=-team/5, top3_share10=.3+rng.random()/5,
                effective_n10=5+rng.random(), scoring_count=10, counted_list_size=10,
                weighted_age10=27+rng.random(), young_share10=.1, rank_momentum=0,
                momentum_missing=0, next_rank=team+1+rng.random(), next_log_points_share=-team/5,
                previous_rank=team+1))
    monkeypatch.setattr(study, 'OUT', tmp_path)
    study.evaluate(pd.DataFrame(rows))
    result = pd.read_csv(tmp_path/'out_of_sample_predictions.csv')
    assert (result.train_last_outcome < result.outcome_year).all()
    assert set(result.outcome_year) == set(range(2022, 2027))
    assert result.groupby(['outcome_year','target','model']).size().eq(6).all()
    comparisons = pd.read_csv(tmp_path/'model_comparisons.csv')
    assert np.allclose(comparisons.mae_improvement, comparisons.baseline_mae-comparisons.model_mae)
    # Changing holdout outcomes cannot change any forecast fitted before those outcomes.
    altered = pd.DataFrame(rows)
    altered.loc[altered.outcome_year.eq(2026), 'next_rank'] += 100
    altered.loc[altered.outcome_year.eq(2026), 'next_log_points_share'] -= 5
    other = tmp_path / 'altered'
    other.mkdir()
    monkeypatch.setattr(study, 'OUT', other)
    study.evaluate(altered)
    changed = pd.read_csv(other/'out_of_sample_predictions.csv')
    assert np.allclose(result.predicted, changed.predicted)
