from __future__ import annotations

from pathlib import Path

import pandas as pd

from uci_points_model.race_team_results import (
    aggregate_team_race_points,
    load_professional_team_aliases,
    parse_result_rows,
    validate_team_result_dataset,
)


RESULT_HTML = """
<html><body><table>
  <tr><th>Pos</th><th>Born</th><th></th><th>Rider</th><th>Team</th><th>UCI</th><th>Time</th></tr>
  <tr>
    <td>1</td><td>2000</td><td></td>
    <td><a href="rider.php?r=101">Winner One</a></td>
    <td><a href="team.php?l=123&team=456">UAE Team Emirates-XRG</a></td>
    <td>125</td><td>04:00:00</td>
  </tr>
  <tr>
    <td>2</td><td>1999</td><td></td>
    <td><a href="rider.php?r=102">Runner Up</a></td>
    <td><a href="team.php?l=124&team=457">Cofidis</a></td>
    <td>85.5</td><td>+ 01</td>
  </tr>
  <tr>
    <td>DNF</td><td>1998</td><td></td>
    <td><a href="rider.php?r=103">Did Not Finish</a></td>
    <td><a href="team.php?l=123&team=456">UAE Team Emirates-XRG</a></td>
    <td></td><td></td>
  </tr>
</table></body></html>
"""


def _manifest(tmp_path: Path) -> Path:
    path = tmp_path / "teams.csv"
    path.write_text(
        "team_slug,team_name,team_class,enabled,aliases\n"
        "uae-team-emirates-xrg,UAE Team Emirates XRG,WT,true,UAE Team Emirates-XRG\n"
        "cofidis,Cofidis,PRT,true,\n",
        encoding="utf-8",
    )
    return path


def test_parse_result_rows_preserves_rider_team_and_zeroes(tmp_path: Path) -> None:
    aliases = load_professional_team_aliases(_manifest(tmp_path))
    race = {
        "race_id": 42,
        "race_name": "Example Classic",
        "year": 2026,
        "category": "1.1",
        "race_type": "One-day",
    }
    result = parse_result_rows(
        RESULT_HTML,
        race=race,
        result_scope="race",
        stage_id="race",
        source_url="https://firstcycling.com/race.php?r=42&y=2026",
        team_aliases=aliases,
        extracted_at_utc="2026-12-12T00:00:00+00:00",
    )
    assert len(result) == 3
    assert result.iloc[0]["rider_id"] == "101"
    assert result.iloc[0]["source_team_key"] == "456"
    assert result.iloc[0]["professional_team_slug"] == "uae-team-emirates-xrg"
    assert result.iloc[1]["professional_team_class"] == "PRT"
    assert result.iloc[2]["finish_status"] == "dnf"
    assert result.iloc[2]["uci_points"] == 0.0


def test_aggregate_team_race_points_sums_gc_and_stages(tmp_path: Path) -> None:
    aliases = load_professional_team_aliases(_manifest(tmp_path))
    race = {
        "race_id": 42,
        "race_name": "Example Tour",
        "year": 2026,
        "category": "2.1",
        "race_type": "Stage race",
    }
    gc = parse_result_rows(
        RESULT_HTML,
        race=race,
        result_scope="gc",
        stage_id="gc",
        source_url="https://firstcycling.com/race.php?r=42&y=2026",
        team_aliases=aliases,
    )
    stage = parse_result_rows(
        RESULT_HTML,
        race=race,
        result_scope="stage",
        stage_id="1",
        source_url="https://firstcycling.com/race.php?r=42&y=2026&e=1",
        team_aliases=aliases,
    )
    result = aggregate_team_race_points(pd.concat([gc, stage], ignore_index=True))
    uae = result.loc[result["professional_team_slug"].eq("uae-team-emirates-xrg")].iloc[0]
    assert uae["gc_points"] == 125.0
    assert uae["stage_points"] == 125.0
    assert uae["actual_points"] == 250.0
    assert uae["rider_count"] == 2
    assert uae["scoring_rider_count"] == 1


def test_validation_reconciles_to_race_total(tmp_path: Path) -> None:
    aliases = load_professional_team_aliases(_manifest(tmp_path))
    race = {
        "race_id": 42,
        "race_name": "Example Classic",
        "year": 2026,
        "category": "1.1",
        "race_type": "One-day",
    }
    riders = parse_result_rows(
        RESULT_HTML,
        race=race,
        result_scope="race",
        stage_id="race",
        source_url="https://firstcycling.com/race.php?r=42&y=2026",
        team_aliases=aliases,
    )
    teams = aggregate_team_race_points(riders)
    snapshot = pd.DataFrame([{"race_id": 42, "year": 2026, "total_points": 210.5}])
    status = pd.DataFrame([{"collection_status": "complete"}])
    report = validate_team_result_dataset(riders, teams, snapshot, status)
    assert report["valid"]
    assert report["race_points_reconciled_count"] == 1
    assert report["worldteam_count_matched"] == 1
    assert report["proteam_count_matched"] == 1


def test_signed_points_and_invalid_numbers():
    import pytest
    from uci_points_model.race_team_results import _parse_number
    assert _parse_number('-15') == -15
    assert _parse_number('−5') == -5
    for value in ['oops', '15 points', 'NaN', 'inf']:
        with pytest.raises(ValueError):
            _parse_number(value)
    race = {'race_id': 42, 'race_name': 'Test', 'year': 2026}
    riders = parse_result_rows(RESULT_HTML.replace('125', '-15'), race=race,
                              result_scope='race', stage_id='race', source_url='test')
    teams = aggregate_team_race_points(riders)
    snapshot = pd.DataFrame([{'race_id': 42, 'year': 2026, 'total_points': 70.5}])
    status = pd.DataFrame([{'collection_status': 'complete'}])
    report = validate_team_result_dataset(riders, teams, snapshot, status)
    assert report['valid'] and report['negative_point_count'] == 1
    assert not validate_team_result_dataset(pd.concat([riders, riders]), teams, snapshot, status)['valid']
    wrong = snapshot.assign(total_points=99)
    assert not validate_team_result_dataset(riders, teams, wrong, status)['valid']
    for value in [float('nan'), float('inf'), 'invalid']:
        bad = riders.copy()
        bad['uci_points'] = bad['uci_points'].astype(object)
        bad.loc[0, 'uci_points'] = value
        assert not validate_team_result_dataset(bad, teams, snapshot, status)['valid']
        with pytest.raises((ValueError, TypeError)):
            aggregate_team_race_points(bad)


def test_professional_aliases_do_not_match_development_teams():
    from uci_points_model.race_team_results import normalize_name
    aliases = load_professional_team_aliases('config/professional_teams_2026.csv')
    for name in ['NSN', 'Tudor', 'Pinarello-Q36.5', 'MBH Bank Ballan Telecom Fort']:
        assert normalize_name(name) in aliases
    for name in ['NSN Development', 'Tudor Pro Cycling Team U23']:
        assert normalize_name(name) not in aliases
