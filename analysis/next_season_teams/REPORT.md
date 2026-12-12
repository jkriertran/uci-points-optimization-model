# Does team depth predict next-season ranking?

Official UCI data: 320 candidate team-seasons, 318 with reconciled rider contributions. 190 out-of-sample team-season forecasts across 2022–2026.

## Primary result

In the 2026 holdout (38 teams), baseline rank MAE was 5.58 places. Adding fixed-top-ten effective contributor depth produced 5.47. Improvement was 0.11 places; paired team-bootstrap 95% interval [-0.11, 0.32]. Positive improvement favors the added predictor.

Simply repeating last season's rank had MAE 3.71, better than every fitted model tested. Depth therefore has no demonstrated robust incremental forecasting value here. The top-30 and recent-era checks do not rescue that conclusion. Raw counted-scorer effects are unstable across the counting-list change.

This tests incremental prediction beyond current points and rank. It does not reproduce the earlier promotion regression, establish causality, or validate a transfer strategy.

## 2026 rank prediction comparisons

| model | rows | baseline_mae | model_mae | mae_improvement | ci_low | ci_high |
| --- | --- | --- | --- | --- | --- | --- |
| strength_plus_concentration | 38 | 5.580 | 5.288 | 0.291 | -0.057 | 0.642 |
| strength_plus_depth | 38 | 5.580 | 5.465 | 0.115 | -0.106 | 0.319 |
| strength_plus_scorer_count | 38 | 5.580 | 4.830 | 0.749 | 0.063 | 1.413 |
| strength_plus_age | 38 | 5.580 | 5.362 | 0.218 | -0.398 | 0.825 |
| strength_plus_momentum | 38 | 5.580 | 5.520 | 0.060 | -0.268 | 0.377 |
| strength_plus_depth_and_age | 38 | 5.580 | 4.938 | 0.642 | -0.124 | 1.397 |
| persistence | 38 | 5.580 | 3.711 | 1.869 | 0.391 | 3.316 |

## Rolling earlier-year rank comparisons

| model | rows | baseline_mae | model_mae | mae_improvement | ci_low | ci_high |
| --- | --- | --- | --- | --- | --- | --- |
| strength_plus_concentration | 152 | 7.568 | 7.550 | 0.018 | -0.073 | 0.112 |
| strength_plus_depth | 152 | 7.568 | 7.564 | 0.005 | -0.042 | 0.051 |
| strength_plus_scorer_count | 152 | 7.568 | 10.963 | -3.395 | -4.543 | -2.388 |
| strength_plus_age | 152 | 7.568 | 7.526 | 0.042 | -0.194 | 0.272 |
| strength_plus_momentum | 152 | 7.568 | 8.060 | -0.491 | -0.829 | -0.224 |
| strength_plus_depth_and_age | 152 | 7.568 | 7.509 | 0.060 | -0.215 | 0.304 |
| persistence | 152 | 7.568 | 6.737 | 0.832 | 0.106 | 1.533 |

## 2026 normalized annual-points comparisons

| model | rows | baseline_mae | model_mae | mae_improvement | ci_low | ci_high |
| --- | --- | --- | --- | --- | --- | --- |
| strength_plus_concentration | 38 | 0.289 | 0.272 | 0.017 | 0.002 | 0.031 |
| strength_plus_depth | 38 | 0.289 | 0.282 | 0.007 | -0.001 | 0.013 |
| strength_plus_scorer_count | 38 | 0.289 | 0.262 | 0.026 | -0.001 | 0.052 |
| strength_plus_age | 38 | 0.289 | 0.281 | 0.008 | -0.018 | 0.034 |
| strength_plus_momentum | 38 | 0.289 | 0.281 | 0.008 | -0.005 | 0.018 |
| strength_plus_depth_and_age | 38 | 0.289 | 0.261 | 0.028 | -0.000 | 0.058 |
| persistence | 38 | 0.289 | 0.236 | 0.053 | 0.023 | 0.082 |

Points error is measured in log share of the season’s top-40 point total, not raw UCI points. Raw annual points are retained in the panel; changing schedules and point scales make raw totals harder to compare.

## Coverage and limitations

- 2 candidate team-seasons were excluded for empty/non-reconciling contribution lists.
- 16 eligible historical predictor rows lack a next-season ranking under the same UCI ID. They are excluded rather than assigned zero points. Results are conditional on next-season presence and do not predict dissolution.
- 0 rows have incomplete age data. All models use the same complete-case evaluation cohort.
- The top 40 is selected independently each year. It includes leading continental teams and is not a pure WorldTeam/ProTeam sample.
- Counted contributions are not full rosters. Older lists generally contain 10 riders and newer ones 20. The main concentration/depth variables use only the top ten positive contributions in every season.
- DataRide Ages is not used; age is reconstructed from birth date at the historical ranking date.
- No outcome-season participation or scoring lists are used to infer preseason roster retention.
- Fixed ridge penalty 10; training standardization only; no holdout tuning. Bootstrap intervals are clustered by team, but are unadjusted for multiple comparisons and do not capture all shared season shocks.

## Sensitivity checks

### sensitivity_top30

| model | rows | model_mae | mae_improvement | ci_low | ci_high |
| --- | --- | --- | --- | --- | --- |
| strength_plus_concentration | 28 | 4.067 | -0.220 | -0.433 | -0.009 |
| strength_plus_depth | 28 | 4.145 | -0.298 | -0.659 | 0.102 |
| strength_plus_scorer_count | 28 | 3.521 | 0.326 | -0.099 | 0.757 |
| strength_plus_age | 28 | 3.800 | 0.047 | -0.427 | 0.526 |
| strength_plus_momentum | 28 | 3.934 | -0.087 | -0.399 | 0.198 |
| strength_plus_depth_and_age | 28 | 3.836 | 0.012 | -0.482 | 0.568 |
| persistence | 28 | 3.107 | 0.740 | 0.009 | 1.490 |

### sensitivity_2023_onward

| model | rows | model_mae | mae_improvement | ci_low | ci_high |
| --- | --- | --- | --- | --- | --- |
| strength_plus_concentration | 38 | 4.075 | 0.093 | -0.429 | 0.585 |
| strength_plus_depth | 38 | 4.115 | 0.052 | -0.487 | 0.559 |
| strength_plus_scorer_count | 38 | 3.905 | 0.263 | -0.637 | 1.182 |
| strength_plus_age | 38 | 4.109 | 0.059 | -0.741 | 0.826 |
| strength_plus_momentum | 38 | 4.198 | -0.031 | -0.123 | 0.027 |
| strength_plus_depth_and_age | 38 | 3.899 | 0.269 | -0.686 | 1.234 |
| persistence | 38 | 3.711 | 0.457 | -0.213 | 1.078 |

## Reproduction

```bash
python -m pip install -r requirements-research.txt
python scripts/collect_team_season_panel.py
python scripts/test_next_season_teams.py
python scripts/report_next_season_study.py
```

The archive `raw_responses.tar.gz` contains the official source responses used in this run; extract it into this directory to reuse the cached inputs without re-downloading them.

Official source: https://dataride.uci.ch/iframe/RankingDetails/238. Exact season IDs, ranking moment IDs and dates are recorded in source_contexts.json.

Next data requirement: dated historical registration rosters and transfer announcements. Scoring-list overlap cannot reliably establish who was on the roster before the prediction cutoff.
