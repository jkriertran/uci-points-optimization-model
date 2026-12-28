# Continental recruits and ProTeam points, 2017–2026

A high prior score was a useful shortlist filter among riders who actually stepped up. Of the 24 recruits with at least 200 reconstructed points, 23 improved the destination team's top 20 in the races studied. The median improvement was 116 points. Among 177 with fewer than 50 points, 105 improved the top 20 and the median gain was five.

## First season on the new team

| Prior road points | Observed riders | Positive gain | Mean added | Median added |
|---|---:|---:|---:|---:|
| Below 50 | 177 | 105 | 26.1 | 5 |
| 50–99 | 65 | 43 | 53.3 | 11 |
| 100–199 | 57 | 41 | 65.9 | 10 |
| 200+ | 24 | 23 | 222.1 | 116 |
| All | 323 | 212 | 53.2 | 9 |

The 325 screened moves include 166 inferred in 2017–20 and 159 screened through public team histories in 2021–26. Two of the latter had no linked finish in the common races. Their outcomes remain missing. Known finishes outside the points count as zero. Only riders who moved to ProTeams enter the study. The data cannot tell us how an unsigned rider or a WorldTeam recruit would have performed for the same team.

The later sample gives a clearer view of recruitment. Across 157 observed recruits the median gain was 8. Among 278 observed transfers from professional teams it was 46. The corresponding means were 53.9 and 119.4. The average Continental recruit would have to cost about 45% as much as the average professional transfer to match that group's points per euro, using ratios of means. These groups differ in role, experience, opportunity and selection. Actual salaries are unknown.

All eight later recruits above the 200-point threshold added points. Their mean was 289.9 and median was 241. Removing Lukáš Kubiš, who added 919, drops the mean to 200. Across all ten seasons, excluding groups of three or more arriving from one team leaves 21 high scorers, all with a positive gain. These small samples give uncertain estimates. Team upgrades, incomplete calendars and uncaptured history can bias them.

Only 162 moves have linked second seasons on the same team. The two-year mean for these riders was 147.3. The 11 paired riders with 200+ prior points averaged 554.9 over the two seasons. These figures condition on retention and a successful team link. The 2020 to 2021 archive boundary and the 2026 intake have no follow-up.

## How the forecast held up

2016 supplies prior results for the first intake. 2017 seeds the estimates. Each of the next nine years uses only earlier cohorts to estimate points by prior-score band. Across 273 observed cases, the mean absolute error for added points was 65.0 versus 68.3 using one historical mean, a 4.9% improvement. Gross points error was 65.3 versus 68.7. When trained exclusively on the later public-history sample, the gross forecast averaged 62.2 points of error versus 64.4 over 139 observations in 2022–26. The bands were chosen for this exploratory study and have no untouched prospective test.

For an equal-cost single signing, compare each year's recruits. Averaging years equally, the highest prior scorer added 367.4 points, choosing uniformly from the best forecast band added 206.6 and choosing uniformly from all observed recruits added 55.8. Selecting by the available historical award sums gave 357.6. Rescoring and historical awards picked the same outcome in eight of nine years. In 2026 the highest prior scorer added just 10. This exercise uses realized destination teams and cannot establish a universal advantage for rescoring. The optimizer uses the higher prior score to break equal-cost ties within a band. The cost-constrained combinations are scenarios and have no historical salary backtest.

## What was rescored

The [October 2026 UCI road regulations](https://assets.ctfassets.net/761l7gh5x5an/6FEzFHeA2oKMBGb5sdIvQ7/e70a2168a479d28d0edcc43f18ec3346/2-ROA-20261019-E.pdf), Part II, pages 84–93, supply the men's scale. The engine looks up finish position, event category and classification. Historical HC uses ProSeries as a proxy. Events otherwise retain their contemporaneous class. See the [joint agreement](https://assets.ctfassets.net/761l7gh5x5an/7dmPhK0u0Cw9p4hGUgeiUk/efdea7da34d05dca485d95490865376e/Joint_Agreements_20240101-E_clean_signed_electronic.pdf) for contract definitions.

The broad placement ledger prices 762,808 of 770,954 retained rows in 2017–26. These are rows after source-specific filtering, not a measure of calendar completeness. The comparable performance measure uses 299,098 finishing records from 1,342 race editions in men's .1 and .Pro races, including historical HC. It includes individual stages, one-day results and final GC. The 2026 source covers those classes only. All nonnegative published awards among 45,791 finishes in that feed matched the table. Signed negative adjustments are kept separate. Team time trial splits, daily leader awards, sanctions and classifications outside this scope do not enter the comparative outcome. No official full-season ranking is implied.

Prior scores use the broader supported road results, including identifiable national and international championships, .2 races and WorldTour events. The early archive identifies classifications from rank resets and winner payouts. Ambiguous blocks are excluded. Early prior scores include identifiable leadership awards where available. From 2021 intake onward the prior records come from rider pages, where leadership days and some championships cannot be recovered. Unsupported results remain missing at placement level. Totals can understate a rider's season. The early data give age in 2021 and use name, country and age to link years. Only named, single-team moves with no observed earlier professional season and signing age 18–25 qualify. A team outside the historical WT and PRT lists is a Continental proxy and may be a club. Later profiles require a Continental origin, age 18–25 and a first observed full pro team, excluding trainee-only, midyear and previous professional entries. Public histories cannot certify contract status.

Team totals use observed roster scores in the common races. Removing one rider costs the excess over the 21st score, floored at zero. Adding riders to a retained roster uses its 20th score and recomputes the top 20 jointly. This is a constant-roster estimate. Unlinked riders, trainees, incomplete race feeds and changes in race allocation can affect the cutoff. The separate reported columns mix historical award regimes. Early reported scores are matched awards. The 2021–25 comparison uses the team panel. In 2026 the official counted list gives bounds by letting the unknown reserve range from zero to the 20th score. An unmatched 2026 rider is assumed uncounted only for these bounds. Unmatched names remain in the audit.

## Running the model

Select **Open recruitment optimizer** in the Streamlit sidebar. Choose a retained roster, remove departing riders, enter estimated annual costs and previous reconstructed scores, then select the budget and up to three slots. The examples are hypothetical. The default mode compares every feasible subset of up to 75 candidates using independent empirical gross point distributions and exact top-20 expectations. It leaves existing race scores unchanged. Recheck with the strongest observation removed, especially for the highest band.

The private reproduction bundle includes frozen inputs. From its root or a project checkout with those inputs run the following commands.

```sh
python -m scripts.rebuild_recruitment inputs --out analysis/recruitment
cp analysis/recruitment/history.csv analysis/recruitment/roster_2026.csv data/recruitment/
python -m pytest tests/test_recruitment.py -q
```

Use years.csv, bands.csv, selection.csv, profile_validation.csv and sensitivity.csv for summary tables. The transfer-level detail is in transfers.csv. The placement and rider ledgers are gzip CSVs. The profile ledger overlaps the race ledger and must never be added to it. Coverage, excluded units, transfer screens, rosters and unmatched names are separate audits.

### Input provenance

- Jesse Korf (2023), [UCI race results 2010–2020, version 2](https://doi.org/10.17632/mkzht8948x.2), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The archive was filtered to men's road rows for 2016–20 and saved as roads. The original CSV SHA-256 was 9c2e62ffc03ab1879cc6ad0bcc29391bd5de8773821b04d32e434074528ebcdb. The division lookup and point estimates are derived.
- Project commit 57ea7ea7e2bd6a3d4793f6792e4c224367baff95, data/imported/procycling_clean_scraped_data, supplies race_page_rider_results.csv.gz, rider_transfer_context_enriched.csv, historical_proteam_rider_panel.csv and transition_continuity_links.csv.
- jkriertran/procycling-clean-scraped-data at a68d53bef33a60360d98d5f1db493eb9a0ddd155 supplies the extracted ProCyclingStats team histories in profiles.json and result table lines in res.json keyed by rider and season. The stored race URL prefix is shortened to @.
- Project main at 1cfc7a75ba62522026649446796895cd281bf9c1 supplies the FirstCycling 2026 results and UCI team ranking extracts under data. Review source URLs in those CSVs for individual records.

## Where the rider scored

Use total prior road points as the primary scouting signal. Race class added little in the recent sample and does not justify a fixed premium or discount. We evaluated 159 screened first-time ProTeam entrants with team histories, training first on 2021 and predicting 141 entrants in 2022–26. Each year used only earlier cohorts. Lower mean absolute error is better.

| Prior information | Season-long team points | .1 and .Pro points, recent | .1 and .Pro points, extended |
|---|---:|---:|---:|
| Test riders | 141 | 139 | 273 |
| Total | 70.65 | 59.91 | 63.80 |
| Class shares only | 80.01 | 64.42 | 64.94 |
| Total + class | 71.79 | 59.35 | 60.64 |
| Total + result type | 71.33 | 60.08 | 65.30 |
| Total + both | 72.47 | 59.80 | 61.98 |

Inputs here sum positive published awards in the available prior result rows. Signed deductions are separate. Missing races, calendar boundaries and unrecognized classifications can make these sums differ from ranking totals. For season-long outcomes we use the UCI column on PCS team points-per-rider pages, including zeros. The project team panel supplies 2021–25 and the December 28, 2026 refresh supplies all 25 new entrants for 2026. These team-attributed numbers can exclude representative-team results. They differ from both the official counted list and the narrower road basket. The extended comparison uses inferred promotions and the common race outcome described above. It seeds in 2017. The two missing covered-race outcomes stay missing.

The total model beat total plus class in five of five season-long tests. Mean within-year Spearman rank correlation was 0.562 versus 0.557. The advantage in absolute error was 1.14 points, with a descriptive 95% interval of 0.43 to 1.71 from 20,000 paired resamples of intake years with forecasts held fixed. With just five years and overlapping training samples, this understates some uncertainty. Increasing shrinkage tenfold reduced the gap to 0.06. In the extended race basket adding class saved 3.16 points on average, with an interval from −2.37 to 7.27 and improvements in five of nine years. These tests are exploratory.

The model uses a ridge regression with an unpenalized intercept, penalty 10 and nonnegative predictions. One input unit represents 100 points. Class deviations subtract a fifth of total points from each class. The five classes are .1, .Pro or historical HC, .2 including U23, championships including Olympics, and remaining awards. Result types are one-day, GC, stage and remaining classifications. Each type subtracts a quarter of the total. Shares use fractions, with zero for unscored riders. The study also tries penalties 1 and 100. Race geography, field strength and opportunity are outside this test.

The standalone season calculator uses published inputs. The roster optimizer continues to use 2026-scale inputs and .1 and .Pro outcomes. Its default empirical bands are unchanged. For continuous total or class forecasts it scales historical outcomes in the corresponding band by the ratio of predicted to historical mean. This preserves empirical zeros for positive forecasts. Joint gains and probabilities assume independent riders. Only mean prediction was validated. Avoid interpreting projections outside the historical range as precise.

After rebuilding the original ledgers, run the following from the private bundle. The team file has rider_id, team_points, team_pos, team_reserve and team_url. The competition rebuild needs both outcome series. The planner reads the derived history and a separate FirstCycling ID lookup.

```sh
python -m scripts.rebuild_point_sources --team-file inputs/points_per_rider_2026.csv
python -m scripts.rebuild_competition
cp analysis/recruitment/{source_history,season_history,field_scores_2026}.csv data/recruitment/
python -m pytest tests/test_recruitment.py tests/test_point_sources.py tests/test_competition.py -q
```

## Strength of competition

The field-weighted total improved the season-long forecast by 1.88 points per recruit (2.7%). It retained the same five highest-ranked riders in every test year. Use it to check a projection, with little evidence yet for changing the shortlist. The optimizer keeps historical bands as its default.

| Forecast input | Season MAE | RMSE | Mean yearly Spearman |
|---|---:|---:|---:|
| Published prior total | 70.65 | 124.03 | 0.562 |
| Total and race class | 71.79 | 128.80 | 0.557 |
| Total and strength, fitted separately | 69.23 | 122.21 | 0.568 |
| Field-weighted total | 68.77 | 120.99 | 0.563 |
| Total, class and strength | 70.34 | 126.18 | 0.568 |

All rows use the same 141 test riders, 2022–26, and the ridge regression above. The outcome is first-year UCI points attributed to the ProTeam on PCS team pages. It excludes some representative-team results. Each year learns from earlier intakes only. The fixed weighting beat total points in five of five years. The paired 95% range for error saved was 0.86–3.13 using 20,000 resamples of whole years with predictions fixed. This is exploratory. Five cohorts, overlapping training sets and several tested variants limit confidence. Removing the five largest improvements after prediction cut the gain to 0.62 points. Using only 58 test riders with at least 80% coverage and positive prior totals, and applying that screen to training too, saved 3.10 points.

### Calculation

1. For a race in year Y, reconstruct each opponent's Y−1 road points using the common 2026 payout scale across supported classes. Use distinct participants from race results, including known nonfinishers where available. Exclude DNS and the focal rider. A stage race uses a single field across stages. Historical fields are a proxy for starters. Missing competitors, calendar gaps and name mismatches can bias estimates.
2. Require at least 20 other riders and 10 with observed previous-year totals. Select the ten strongest known opponents. For each previous total p, compute (p − 100) / (p + 100). Average the ten contributions to get field strength. A 100-point opponent is neutral. This benchmark and the half-weight below are modeling choices.
3. Sum each award times its field strength to obtain delta. Rated points are the sum of awards in qualifying fields. Unrated awards contribute zero to delta and remain in the total. The fixed model uses prior + 0.5 × delta, bounding each multiplier between 0.5 and 1.5. The learned version estimates separate slopes on prior and delta. Raw prior determines the optimizer's empirical band in all modes. No UCI points or actual standings change.
4. Prior scores for season forecasts are positive recorded awards. For the roster optimizer use the 2026 scale. Opponent IDs are provider IDs within a source. At the 2021 and 2026 boundaries, join only unique normalized name tokens. The 2020 profile-to-archive crosswalk is in the rebuild script. No 2015 ledger is available, so the extended 2017 seed gets neutral adjustments.

### Limits and use

The broad season test rates 6,298.57 of 9,461.89 prior points. The 2026 automatic lookup covers only .1 and .Pro races. It contains 1,280 scorers across all teams and does not certify neo-pro eligibility. Mimicking that narrower input at test time rates 25.2% of prior points. Season error goes from 70.65 to 69.49 and improves in four of five years. On the optimizer's 139 recent .1 and .Pro outcomes the equivalent current-scale error goes from 59.18 to 58.29. With broad inputs it reaches 57.75.

Choose **Field-weighted total** or **Total + field strength (learned)**. Search the lookup by rider name, enter the FirstCycling ID, include all prior points in the total and set manual values to zero. For a custom breakdown use ID 0 and enter rated points and delta. The season calculator and optimizer fit different outcomes. The coverage label should guide how much confidence to place in the adjustment. Keep projections separate from actual points and contract availability.

The private rebuild writes opponent_audit.csv (year is intake year, one after the race), competition_tests.csv, rider predictions, limited-coverage tests, and a scouting table if watchlist_2027.csv is present. The audit may include multiple awards at one race. Do not add the published and current columns together.
