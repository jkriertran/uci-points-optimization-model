# Next-season team strength: test design

The primary hypothesis is whether fixed-top-10 contributor depth improves next-season
ranking predictions beyond current rank and relative annual points. This is not a
promotion model and does not test the causal effect of hiring more scorers.

- Population: each year's top 40 teams in the official UCI year-end world team ranking,
  2019–2026. Not a cohort selected using present-day team membership.
- Identity: UCI ObjectId links consecutive seasons; name changes do not break links.
  Disappearances, mergers or re-identifications without a matching ID are missing outcomes,
  not zero points. Report attrition explicitly; predictions are conditional on an observed
  next-season ranking.
- Targets: next-season world team rank and log share of the next season's top-40 point
  total. The second outcome reduces sensitivity to changes in the calendar and point scale.
  Future aggregate points are used only to define labels, never as predictors.
- Baseline: current rank plus log current points / current top-40 point total.
- Additions: top-three share of the top-ten positive contribution total; effective number
  of contributors within that same top ten; positive counted-scorer count with counted-list
  length; top-ten points-weighted age and under-25 share; previous rank momentum.
- Contribution lists are capped and are not complete rosters. Raw scoring-rider count
  cannot reproduce a full-roster breadth study. Fixed-top-ten depth is the primary test.
- Ages are reconstructed from birth dates at the historical ranking date, not today's age.
- Known prior-season momentum is zero-filled when absent, with a missingness indicator.
- Estimator: standardized ridge regression, fixed penalty 10. No tuning against test years.
  Predicted ranks are bounded below at 1 for every model. Simple rank/point-share persistence
  is also reported so an improvement over the fitted baseline is not mistaken for beating
  every simple alternative.
- Rolling evaluation: predict 2022, 2023, 2024 and 2025 using strictly earlier outcome years.
  Final holdout: 2026. Compare identical complete-case rows for all fitted models.
- Metrics: rank MAE and within-year Spearman; log-point-share MAE. Improvement is baseline
  absolute error minus model absolute error. Positive values favor the added predictor.
- Uncertainty: 2,000 paired bootstrap resamples clustered by team, with a fixed seed.
  This does not fully capture shared season shocks; intervals are exploratory and not
  adjusted for testing multiple predictor sets.
- Input quality: reject contribution sums differing from team points by more than 0.11
  points; retain discrepancy reports and raw official responses. Do not force reconciliation.
- Retention/transfers require historical registration rosters and announcement cutoffs.
  Do not infer them from who eventually scores in the outcome season: that leaks outcomes.

Follow-up sensitivity checks will restrict evaluation to a stable counting era and
stronger teams. They are robustness checks, not replacements selected for better results.
