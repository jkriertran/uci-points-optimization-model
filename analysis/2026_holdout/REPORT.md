# 2026 Race-Opportunity Holdout Evaluation

## Decision summary

The historical model was evaluated on 131 of 149 completed 2026 races that had prior same-category history. Its Spearman rank correlation was 0.647 (bootstrap 95% CI 0.525 to 0.741).
The model's top 27 captured 88.8% of the efficiency available in the actual top 27, with 70.4% exact overlap.
The strongest simple benchmark by rank correlation was points_only at 0.681.
The optimized model trailed points-only by 0.034 Spearman; the paired-bootstrap 95% interval for optimized minus points-only was -0.123 to 0.053. This does not establish incremental predictive value beyond the points structure.
The score still separated broad opportunity tiers: the top predicted quintile averaged 36.1 actual efficiency versus 15.9 in the bottom quintile (2.27x).

## Evaluation design

- Training and parameter selection used only 2021–2025 editions.
- 2026 remained untouched until the final evaluation.
- A race was eligible only when the same race ID and category appeared in training.
- The primary outcome is 2026 top-10 UCI points divided by observed top-10 field form.
- Rankings are more meaningful than exact score levels because the model is an opportunity ranker.
- The points-only benchmark uses historical top-10-points percentiles without field-strength inputs.

## Model comparison

| model | races | top_k | spearman | top_k_precision | top_k_value_capture | top_k_mean_efficiency | top_k_lift_vs_all | mean_absolute_rank_error |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| points_only | 131 | 27 | 0.681 | 0.704 | 0.886 | 35.809 | 1.526 | 21.924 |
| optimized | 131 | 27 | 0.647 | 0.704 | 0.888 | 35.902 | 1.530 | 24.519 |
| historical_mean | 131 | 27 | 0.646 | 0.593 | 0.856 | 34.584 | 1.474 | 24.832 |
| category_only | 131 | 27 | 0.583 | 0.667 | 0.877 | 35.454 | 1.511 | 25.412 |
| default_weights | 131 | 27 | 0.567 | 0.556 | 0.809 | 32.688 | 1.393 | 27.580 |
| previous_edition | 131 | 27 | 0.521 | 0.519 | 0.785 | 31.706 | 1.352 | 28.267 |
| field_softness_only | 131 | 27 | 0.351 | 0.481 | 0.787 | 31.825 | 1.357 | 33.466 |

## Selected weights

| top10_points | winner_points | field_softness | depth_softness | finish_rate |
| --- | --- | --- | --- | --- |
| 0.395 | 0.073 | 0.034 | 0.478 | 0.021 |

## Subgroup performance

| dimension | group | races | spearman | top_k_precision | top_k_lift_vs_all |
| --- | --- | --- | --- | --- | --- |
| race_type | One-day | 84 | 0.514 | 0.353 | 1.334 |
| race_type | Stage race | 47 | 0.656 | 0.600 | 1.392 |
| category | 1.1 | 52 | 0.235 | 0.182 | 1.100 |
| category | 1.Pro | 32 | 0.207 | 0.714 | 1.341 |
| category | 2.1 | 26 | 0.553 | 0.500 | 1.124 |
| category | 2.Pro | 21 | 0.209 | 0.600 | 1.267 |

## Score calibration by quintile

Quintile 5 is the model's most attractive group.

| predicted_quintile | races | mean_predicted_score | mean_actual_efficiency | median_actual_efficiency |
| --- | --- | --- | --- | --- |
| 1 | 27 | 25.650 | 15.912 | 15.517 |
| 2 | 26 | 38.223 | 18.676 | 16.717 |
| 3 | 26 | 48.479 | 21.891 | 20.731 |
| 4 | 26 | 62.603 | 24.969 | 23.658 |
| 5 | 26 | 77.886 | 36.136 | 32.388 |

## Highest-ranked 2026 calls

| race_id | race_name_2026 | category | race_type | train_editions | optimized_score | actual_efficiency | predicted_rank | actual_rank | rank_error |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 152 | Tour of Türkiye | 2.Pro | Stage race | 4 | 93.795 | 53.838 | 1 | 4 | -3 |
| 193 | Tour de Wallonie | 2.Pro | Stage race | 5 | 92.826 | 49.458 | 2 | 6 | -4 |
| 128 | Tour de Langkawi | 2.Pro | Stage race | 4 | 86.733 | 62.254 | 3 | 2 | 1 |
| 175 | 4 Jours de Dunkerque | 2.Pro | Stage race | 4 | 86.443 | 44.051 | 4 | 9 | -5 |
| 45 | Tour of Britain | 2.Pro | Stage race | 5 | 86.303 | 41.390 | 5 | 11 | -6 |
| 60 | Baloise Belgium Tour | 2.Pro | Stage race | 5 | 84.523 | 30.717 | 6 | 25 | -19 |
| 765 | Tour de Hongrie | 2.Pro | Stage race | 3 | 82.484 | 40.774 | 7 | 12 | -5 |
| 36 | Lidl Deutschland Tour | 2.Pro | Stage race | 5 | 82.399 | 37.228 | 8 | 14 | -6 |
| 192 | Vuelta a Burgos | 2.Pro | Stage race | 5 | 78.734 | 20.236 | 9 | 74 | -65 |
| 168 | Flandrien 0.0 Classic | 1.Pro | One-day | 5 | 78.563 | 20.000 | 10 | 77 | -67 |

## Largest rank misses

| race_id | race_name_2026 | category | race_type | train_editions | optimized_score | actual_efficiency | predicted_rank | actual_rank | rank_error |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 190 | Tre Valli Varesine | 1.Pro | One-day | 4 | 36.647 | 36.986 | 98 | 15 | 83 |
| 132 | Tour de Taiwan | 2.1 | Stage race | 4 | 71.996 | 15.439 | 23 | 104 | -81 |
| 274 | Trofeo Andratx - Pollença | 1.1 | One-day | 4 | 31.885 | 27.835 | 114 | 34 | 80 |
| 537 | Circuit de Wallonie | 1.1 | One-day | 4 | 22.883 | 25.234 | 120 | 41 | 79 |
| 28 | Paris - Tours | 1.Pro | One-day | 5 | 66.015 | 15.789 | 32 | 101 | -69 |
| 16539 | Tour of Binzhou | 1.1 | One-day | 1 | 35.642 | 27.000 | 104 | 36 | 68 |
| 50 | Veenendaal Classic | 1.1 | One-day | 3 | 16.927 | 21.951 | 128 | 60 | 68 |
| 168 | Flandrien 0.0 Classic | 1.Pro | One-day | 5 | 78.563 | 20.000 | 10 | 77 | -67 |
| 192 | Vuelta a Burgos | 2.Pro | Stage race | 5 | 78.734 | 20.236 | 9 | 74 | -65 |
| 18948 | Andorra MoraBanc Clàssica | 1.1 | One-day | 1 | 38.163 | 29.032 | 92 | 28 | 64 |

## Data-quality sensitivity

Historical extended-startlist coverage is inconsistent: filtering training editions to start lists of at least 30 riders retained 266 of 688 rows and covered 79 2026 races. On that subset, Spearman was 0.647.
422 of 688 historical rows (61.3%) contain fewer than 30 riders in the extended-startlist table.

This sensitivity is important because many historical FirstCycling extended-startlist pages contain only a small subset of riders, while 2026 pages are mostly complete. The backtest is therefore informative about direction and ranking, but its field-strength calibration should not be treated as production-ready until historical start lists are normalized.

## Reproduction

```bash
PYTHONPATH=. python scripts/evaluate_2026_holdout.py
```
