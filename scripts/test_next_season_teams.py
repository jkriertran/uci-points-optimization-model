"""Temporal, out-of-sample test of team depth beyond current strength.

Pre-specified ridge penalty=10; no tuning on evaluation years. 2022–2025 are
rolling evaluation years; 2026 is the final holdout. No future roster proxies.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'analysis/next_season_teams'
RAW = OUT / 'raw'
BASE = ['current_rank', 'log_points_share']
MODELS = {
    'strength_baseline': BASE,
    'strength_plus_concentration': BASE + ['top3_share10'],
    'strength_plus_depth': BASE + ['effective_n10'],
    'strength_plus_scorer_count': BASE + ['scoring_count', 'counted_list_size'],
    'strength_plus_age': BASE + ['weighted_age10', 'young_share10'],
    'strength_plus_momentum': BASE + ['rank_momentum', 'momentum_missing'],
    'strength_plus_depth_and_age': BASE + ['top3_share10', 'effective_n10', 'weighted_age10', 'young_share10'],
}


def load(name):
    return json.loads((RAW / f'{name}.json').read_text())


def build_panel():
    rankings = []
    rows = []
    reconciliation = []
    for context in json.loads((OUT / 'source_contexts.json').read_text()):
        year = context['year']
        ranking = load(f'rankings_{year}')['data']
        denom = sum(float(r['Points']) for r in ranking if int(r['Rank']) <= 40)
        for r in ranking:
            rankings.append(dict(year=year, team_id=r['ObjectId'], name=r['TeamName'],
                                 rank=int(r['Rank']), points=float(r['Points']),
                                 log_points_share=np.log(max(float(r['Points']) / denom, 1e-9))))
        for team in [r for r in ranking if int(r['Rank']) <= 40]:
            riders = load(f'riders_{year}_{team["ObjectId"]}')['data']
            points = np.array([float(r['Points'] or 0) for r in riders])
            gap = float(points.sum() - float(team['Points']))
            reconciliation.append(dict(year=year, team_id=team['ObjectId'], team_name=team['TeamName'],
                                       rows=len(riders), points_gap=gap,
                                       sanctions=sum(float(r.get('SanctionPoints') or 0) for r in riders)))
            if not len(riders) or abs(gap) > .11:
                continue
            order = np.argsort(-points)[:10]
            positive = np.maximum(points[order], 0)
            shares = positive / positive.sum()
            ages = []
            for idx in order:
                date = re.search(r'-?\d+', str(riders[idx].get('BirthDate') or ''))
                if not date:
                    ages.append(np.nan)
                else:
                    birth = datetime.fromtimestamp(int(date[0]) / 1000, timezone.utc)
                    ages.append((datetime.fromisoformat(context['ranking_date']).replace(tzinfo=timezone.utc) - birth).days / 365.25)
            ages = np.array(ages)
            rows.append(dict(year=year, team_id=team['ObjectId'], team_name=team['TeamName'],
                current_rank=int(team['Rank']), annual_points=float(team['Points']),
                log_points_share=np.log(float(team['Points']) / denom),
                top3_share10=float(shares[:3].sum()), effective_n10=float(1 / np.square(shares).sum()),
                scoring_count=int((points > 0).sum()), counted_list_size=len(riders),
                weighted_age10=float(np.sum(shares * ages)),
                young_share10=float(shares[ages < 25].sum()) if np.isfinite(ages).all() else np.nan,
                ranking_date=context['ranking_date']))
    panel = pd.DataFrame(rows)
    ranking = pd.DataFrame(rankings)
    previous = ranking[['year','team_id','rank']].rename(columns={'rank':'previous_rank'})
    previous['year'] += 1
    panel = panel.merge(previous, on=['year','team_id'], how='left', validate='one_to_one')
    panel['rank_momentum'] = panel.previous_rank - panel.current_rank
    panel['momentum_missing'] = panel.rank_momentum.isna().astype(int)
    panel['rank_momentum'] = panel.rank_momentum.fillna(0)
    following = ranking[['year','team_id','rank','points','log_points_share']].rename(
        columns={'rank':'next_rank','points':'next_points','log_points_share':'next_log_points_share'})
    following['year'] -= 1
    panel = panel.merge(following, on=['year','team_id'], how='left', validate='one_to_one')
    panel['outcome_year'] = panel.year + 1
    panel.to_csv(OUT / 'team_season_panel.csv', index=False)
    pd.DataFrame(reconciliation).to_csv(OUT / 'contribution_reconciliation.csv', index=False)
    ranking.to_csv(OUT / 'all_team_rankings.csv', index=False)
    return panel


def evaluate(panel, test_years=range(2022, 2027)):
    predictions = []
    features_all = list(dict.fromkeys(sum(MODELS.values(), [])))
    # Equal complete-case cohort for model comparisons, including baseline.
    usable = panel.dropna(subset=features_all + ['next_rank','next_log_points_share']).copy()
    for test_year in test_years:
        train = usable[usable.outcome_year < test_year]
        test = usable[usable.outcome_year.eq(test_year)]
        assert train.outcome_year.max() < test_year
        for target in ['next_rank', 'next_log_points_share']:
            for name, features in MODELS.items():
                model = make_pipeline(StandardScaler(), Ridge(alpha=10))
                model.fit(train[features], train[target])
                pred = model.predict(test[features])
                if target == 'next_rank':
                    pred = np.maximum(1, pred)
                for (_, row), estimate in zip(test.iterrows(), pred):
                    predictions.append(dict(model=name, target=target, outcome_year=test_year,
                        team_id=row.team_id, team_name=row.team_name, actual=row[target],
                        predicted=estimate, train_rows=len(train), train_last_outcome=int(train.outcome_year.max())))
            # Naive persistence is a separately reported baseline.
            for _, row in test.iterrows():
                predictions.append(dict(model='persistence',target=target,outcome_year=test_year,
                    team_id=row.team_id,team_name=row.team_name,actual=row[target],
                    predicted=row.current_rank if target=='next_rank' else row.log_points_share,
                    train_rows=0,train_last_outcome=test_year-1))
    pred = pd.DataFrame(predictions)
    pred['absolute_error'] = (pred.actual - pred.predicted).abs()
    pred.to_csv(OUT / 'out_of_sample_predictions.csv', index=False)
    metrics = []
    for (target, year, model), g in pred.groupby(['target','outcome_year','model']):
        metrics.append(dict(target=target, outcome_year=year, model=model, teams=len(g),
                            mae=g.absolute_error.mean(), spearman=g.actual.corr(g.predicted,method='spearman')))
    pd.DataFrame(metrics).to_csv(OUT / 'yearly_metrics.csv',index=False)
    comparisons = []
    rng = np.random.default_rng(20261212)
    for target in pred.target.unique():
        for period, years in [('rolling_2022_2025',range(2022,2026)),('holdout_2026',[2026])]:
            p = pred[pred.target.eq(target) & pred.outcome_year.isin(years)]
            base = p[p.model.eq('strength_baseline')]
            for model_name in list(MODELS)[1:] + ['persistence']:
                other = p[p.model.eq(model_name)]
                paired = base.merge(other,on=['team_id','outcome_year'],suffixes=('_base','_other'),validate='one_to_one')
                paired['improvement'] = paired.absolute_error_base-paired.absolute_error_other
                # Cluster bootstrap retains repeated observations of a team together.
                groups = paired.groupby('team_id').improvement.agg(['sum','count'])
                sums, counts = groups['sum'].to_numpy(),groups['count'].to_numpy()
                draws = rng.integers(0,len(groups),size=(2000,len(groups)))
                boot = sums[draws].sum(axis=1)/counts[draws].sum(axis=1)
                comparisons.append(dict(target=target,period=period,model=model_name,rows=len(paired),
                    baseline_mae=paired.absolute_error_base.mean(),model_mae=paired.absolute_error_other.mean(),
                    mae_improvement=paired.improvement.mean(),
                    ci_low=np.quantile(boot,.025),ci_high=np.quantile(boot,.975)))
    comparisons=pd.DataFrame(comparisons)
    comparisons.to_csv(OUT/'model_comparisons.csv',index=False)
    summary = dict(team_seasons=len(panel), historical_predictor_rows=int(panel.year.lt(2026).sum()),
        missing_next_ranking=int((panel.year.lt(2026)&panel.next_rank.isna()).sum()),
        missing_age=int(panel.weighted_age10.isna().sum()),
        comparable_transition_rows=len(usable),
        evaluated_transitions=int(len(pred[pred.target.eq('next_rank')&pred.model.eq('strength_baseline')])),
        counted_list_sizes=panel.groupby('year').counted_list_size.agg(['min','max','median']).to_dict('index'))
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))
    print(comparisons[comparisons.target.eq('next_rank')].to_string(index=False))
    return comparisons


if __name__ == '__main__':
    panel = build_panel()
    evaluate(panel)
    main_out = OUT
    OUT = main_out / 'sensitivity_top30'
    OUT.mkdir(exist_ok=True)
    evaluate(panel[panel.current_rank.le(30)])
    OUT = main_out / 'sensitivity_2023_onward'
    OUT.mkdir(exist_ok=True)
    evaluate(panel[panel.year.ge(2023)], test_years=[2025, 2026])
