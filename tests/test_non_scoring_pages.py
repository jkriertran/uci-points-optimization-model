from argparse import Namespace
import json
from pathlib import Path
import pandas as pd
from scripts import build_team_race_results as collector


def test_cancelled_pages_are_accounted_for_with_evidence(tmp_path, monkeypatch):
    snapshot = tmp_path / 'snapshot.csv'
    pd.DataFrame([dict(race_id=74, year=2026, month=2, race_name='Murcia', category='2.1',
                       race_type='Stage race', stage_count=2, total_points=5)]).to_csv(snapshot, index=False)
    args = Namespace(race_snapshot=str(snapshot), team_manifest='config/professional_teams_2026.csv',
        years=[2026], race_ids=None, max_races=None, resume=False, delay_seconds=0,
        minimum_complete_share=1, **{name: str(tmp_path / file) for name, file in
        [('rider_out','riders.csv'),('team_out','teams.csv'),('status_out','status.csv'),('report_out','report.json')]})
    monkeypatch.setattr(collector, 'parse_args', lambda: args)
    class Client:
        def __init__(self, **kwargs): pass
        def fetch_html(self, path, params):
            if params.get('e') == '1':
                return '<table><tr><th>Pos</th><th>Rider</th><th>Team</th><th>UCI</th></tr><tr><td>1</td><td><a href="rider.php?r=1">A</a></td><td>NSN</td><td>5</td></tr></table>'
            return '<select name="e"><option value="1">1</option><option value="2">2</option></select>'
    monkeypatch.setattr(collector, 'FirstCyclingClient', Client)
    collector.main()
    status = pd.read_csv(args.status_out).iloc[0]
    assert status.collection_status == 'complete'
    assert status.expected_result_pages == status.parsed_result_pages == 1
    assert status.non_scoring_result_pages == 2
    assert 'https://' in status.non_scoring_notes
    assert json.loads(Path(args.report_out).read_text())['valid']
