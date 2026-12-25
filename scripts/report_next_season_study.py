"""Render reproducible research summary and comparison figure."""
import importlib.metadata
import json
import platform
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'analysis/next_season_teams'


def table(frame):
    columns = list(frame.columns)
    lines = ['| ' + ' | '.join(columns) + ' |', '| ' + ' | '.join(['---']*len(columns)) + ' |']
    for row in frame.itertuples(index=False, name=None):
        lines.append('| ' + ' | '.join(f'{v:.3f}' if isinstance(v,float) else str(v) for v in row) + ' |')
    return '\n'.join(lines)


def main():
    comparisons = pd.read_csv(OUT/'model_comparisons.csv')
    summary = json.loads((OUT/'summary.json').read_text())
    panel = pd.read_csv(OUT/'team_season_panel.csv')
    reconciliation = pd.read_csv(OUT/'contribution_reconciliation.csv')
    rejected = reconciliation[reconciliation.points_gap.abs().gt(.11) | reconciliation.rows.eq(0)]
    rank = comparisons[comparisons.target.eq('next_rank') & comparisons.period.eq('holdout_2026')]
    depth = rank[rank.model.eq('strength_plus_depth')].iloc[0]
    persistence = rank[rank.model.eq('persistence')].iloc[0]
    lines = ['# Does team depth predict next-season ranking?', '',
        f"Official UCI data: {len(reconciliation)} candidate team-seasons, {summary['team_seasons']} with reconciled rider contributions. "
        f"{summary['evaluated_transitions']} out-of-sample team-season forecasts across 2022–2026.", '',
        '## Primary result', '',
        f"In the 2026 holdout ({int(depth.rows)} teams), baseline rank MAE was {depth.baseline_mae:.2f} places. "
        f"Adding fixed-top-ten effective contributor depth produced {depth.model_mae:.2f}. "
        f"Improvement was {depth.mae_improvement:.2f} places; paired team-bootstrap 95% interval "
        f"[{depth.ci_low:.2f}, {depth.ci_high:.2f}]. Positive improvement favors the added predictor.", '',
        f"Simply repeating last season's rank had MAE {persistence.model_mae:.2f}, better than every fitted model tested. "
        "Depth therefore has no demonstrated robust incremental forecasting value here. The top-30 and recent-era "
        "checks do not rescue that conclusion. Raw counted-scorer effects are unstable across the counting-list change.", '',
        'This tests incremental prediction beyond current points and rank. It does not reproduce the earlier promotion regression, '
        'establish causality, or validate a transfer strategy.', '',
        '## 2026 rank prediction comparisons', '',
        table(rank[['model','rows','baseline_mae','model_mae','mae_improvement','ci_low','ci_high']]), '',
        '## Rolling earlier-year rank comparisons', '',
        table(comparisons[comparisons.target.eq('next_rank') & comparisons.period.eq('rolling_2022_2025')][
            ['model','rows','baseline_mae','model_mae','mae_improvement','ci_low','ci_high']]), '',
        '## 2026 normalized annual-points comparisons', '',
        table(comparisons[comparisons.target.eq('next_log_points_share') & comparisons.period.eq('holdout_2026')][
            ['model','rows','baseline_mae','model_mae','mae_improvement','ci_low','ci_high']]), '',
        'Points error is measured in log share of the season’s top-40 point total, not raw UCI points. '
        'Raw annual points are retained in the panel; changing schedules and point scales make raw totals harder to compare.', '',
        '## Coverage and limitations', '',
        f"- {len(rejected)} candidate team-seasons were excluded for empty/non-reconciling contribution lists.",
        f"- {summary['missing_next_ranking']} eligible historical predictor rows lack a next-season ranking under the same UCI ID. "
        "They are excluded rather than assigned zero points. Results are conditional on next-season presence and do not predict dissolution.",
        f"- {summary['missing_age']} rows have incomplete age data. All models use the same complete-case evaluation cohort.",
        '- The top 40 is selected independently each year. It includes leading continental teams and is not a pure WorldTeam/ProTeam sample.',
        '- Counted contributions are not full rosters. Older lists generally contain 10 riders and newer ones 20. '
        'The main concentration/depth variables use only the top ten positive contributions in every season.',
        '- DataRide Ages is not used; age is reconstructed from birth date at the historical ranking date.',
        '- No outcome-season participation or scoring lists are used to infer preseason roster retention.',
        '- Fixed ridge penalty 10; training standardization only; no holdout tuning. Bootstrap intervals are clustered by team, '
        'but are unadjusted for multiple comparisons and do not capture all shared season shocks.', '',
        '## Sensitivity checks', '']
    for label in ['sensitivity_top30','sensitivity_2023_onward']:
        c=pd.read_csv(OUT/label/'model_comparisons.csv')
        c=c[c.target.eq('next_rank') & c.period.eq('holdout_2026')]
        lines += [f'### {label}', '', table(c[['model','rows','model_mae','mae_improvement','ci_low','ci_high']]), '']
    lines += ['## Reproduction', '', '```bash',
        'python -m pip install -r requirements-research.txt',
        'python scripts/collect_team_season_panel.py',
        'python scripts/test_next_season_teams.py',
        'python scripts/report_next_season_study.py', '```', '',
        'The archive `raw_responses.tar.gz` contains the official source responses used in this run; '
        'extract it into this directory to reuse the cached inputs without re-downloading them.', '',
        'Official source: https://dataride.uci.ch/iframe/RankingDetails/238. '
        'Exact season IDs, ranking moment IDs and dates are recorded in source_contexts.json.', '',
        'Next data requirement: dated historical registration rosters and transfer announcements. '
        'Scoring-list overlap cannot reliably establish who was on the roster before the prediction cutoff.']
    (OUT/'REPORT.md').write_text('\n'.join(lines)+'\n')
    package_versions = {name:importlib.metadata.version(name) for name in ['numpy','pandas','scipy','scikit-learn','requests','matplotlib']}
    (OUT/'software_versions.json').write_text(json.dumps({'python':platform.python_version(),**package_versions},indent=2)+'\n')
    data=rank.copy()
    fig, ax=plt.subplots(figsize=(9,4.5),layout='constrained')
    ax.errorbar(data.mae_improvement,range(len(data)),
        xerr=[data.mae_improvement-data.ci_low,data.ci_high-data.mae_improvement],fmt='o',color='#176c82',capsize=4)
    ax.axvline(0,color='gray',linestyle='--')
    ax.set_yticks(range(len(data)),data.model.str.replace('strength_plus_','').str.replace('_',' ').replace({'persistence':'repeat last rank'}))
    ax.set_xlabel('Reduction in rank error vs current-strength baseline (places)')
    ax.set_title('2026 holdout: do extra predictors improve team rankings?\nPaired team-bootstrap 95% intervals; right of zero is better')
    ax.spines[['top','right']].set_visible(False)
    fig.savefig(OUT/'holdout_rank_improvement.png',dpi=180)


if __name__ == '__main__':
    main()
