from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

from bs4 import BeautifulSoup
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from uci_points_model.fc_client import FirstCyclingClient, _extract_stage_identifiers
from uci_points_model.race_environment import build_firstcycling_url
from uci_points_model.race_team_results import (
    COLLECTION_STATUS_COLUMNS,
    RIDER_RESULT_COLUMNS,
    aggregate_team_race_points,
    load_professional_team_aliases,
    parse_result_rows,
    validate_team_result_dataset,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect rider results and aggregate actual UCI points by team and race."
    )
    parser.add_argument("--race-snapshot", default="data/race_editions_snapshot.csv")
    parser.add_argument("--team-manifest", default="config/professional_teams_2026.csv")
    parser.add_argument("--rider-out", default="data/rider_race_results_2026.csv")
    parser.add_argument("--team-out", default="data/team_race_points_2026.csv")
    parser.add_argument("--status-out", default="data/team_race_collection_status_2026.csv")
    parser.add_argument("--report-out", default="data/team_race_results_validation_2026.json")
    parser.add_argument("--years", nargs="+", type=int, default=[2026])
    parser.add_argument("--race-ids", nargs="+", type=int)
    parser.add_argument("--max-races", type=int)
    parser.add_argument("--delay-seconds", type=float, default=2.0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--minimum-complete-share", type=float, default=0.95)
    return parser.parse_args()


def _write_csv(frame: pd.DataFrame, path: Path, columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    output = frame.copy()
    for column in columns:
        if column not in output.columns:
            output[column] = pd.NA
    output[columns].to_csv(path, index=False)


def _load_csv(path: Path, columns: list[str], resume: bool) -> pd.DataFrame:
    if not resume or not path.exists():
        return pd.DataFrame(columns=columns)
    frame = pd.read_csv(path, low_memory=False)
    for column in columns:
        if column not in frame.columns:
            frame[column] = pd.NA
    return frame[columns]


def main() -> None:
    args = parse_args()
    races = pd.read_csv(args.race_snapshot, low_memory=False)
    races = races.loc[races["year"].isin(args.years)].copy()
    if args.race_ids:
        races = races.loc[races["race_id"].isin(args.race_ids)]
    races = races.sort_values(["year", "month", "race_name", "race_id"])
    if args.max_races is not None:
        races = races.head(max(0, args.max_races))

    rider_path = Path(args.rider_out)
    status_path = Path(args.status_out)
    rider_results = _load_csv(rider_path, RIDER_RESULT_COLUMNS, args.resume)
    statuses = _load_csv(status_path, COLLECTION_STATUS_COLUMNS, args.resume)
    complete_keys = {
        (int(row.race_id), int(row.year))
        for row in statuses.itertuples(index=False)
        if str(row.collection_status) == "complete"
    }
    exceptions = json.loads((ROOT / "config/non_scoring_result_pages.json").read_text())
    team_aliases = load_professional_team_aliases(args.team_manifest)
    client = FirstCyclingClient(
        force_firecrawl=True,
        firecrawl_delay_seconds=args.delay_seconds,
    )

    for index, race in enumerate(races.to_dict(orient="records"), start=1):
        race_id = int(race["race_id"])
        year = int(race["year"])
        key = (race_id, year)
        if key in complete_keys:
            continue
        print(f"[{index}/{len(races)}] {year} {race_id} {race['race_name']}", flush=True)

        rider_results = rider_results.loc[
            ~(
                pd.to_numeric(rider_results["race_id"], errors="coerce").eq(race_id)
                & pd.to_numeric(rider_results["year"], errors="coerce").eq(year)
            )
        ].copy()
        statuses = statuses.loc[
            ~(
                pd.to_numeric(statuses["race_id"], errors="coerce").eq(race_id)
                & pd.to_numeric(statuses["year"], errors="coerce").eq(year)
            )
        ].copy()

        extracted_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        parsed_frames: list[pd.DataFrame] = []
        errors: list[str] = []
        excluded = {str(row["stage_id"]): row for row in exceptions if row["race_id"] == race_id and row["year"] == year}
        excluded_used = []
        stage_ids: list[str] = []
        base_url = build_firstcycling_url(race_id, year)
        try:
            base_html = client.fetch_html("race.php", params={"r": race_id, "y": year})
            stage_ids = _extract_stage_identifiers(BeautifulSoup(base_html, "html.parser"))
            base_scope = "gc" if str(race.get("race_type")) == "Stage race" else "race"
            parsed_frames.append(
                parse_result_rows(
                    base_html,
                    race=race,
                    result_scope=base_scope,
                    stage_id=base_scope,
                    source_url=base_url,
                    team_aliases=team_aliases,
                    extracted_at_utc=extracted_at,
                )
            )
        except Exception as exc:  # noqa: BLE001
            if "gc" in excluded and str(race.get("race_type")) == "Stage race":
                excluded_used.append("gc")
            else:
                errors.append(f"base: {exc}")

        for stage_id in stage_ids:
            stage_url = build_firstcycling_url(race_id, year, stage_id)
            stage_html = None
            try:
                stage_html = client.fetch_html(
                    "race.php", params={"r": race_id, "y": year, "e": stage_id}
                )
                parsed_frames.append(
                    parse_result_rows(
                        stage_html,
                        race=race,
                        result_scope="stage",
                        stage_id=str(stage_id),
                        source_url=stage_url,
                        team_aliases=team_aliases,
                        extracted_at_utc=extracted_at,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                if str(stage_id) in excluded:
                    excluded_used.append(str(stage_id))
                else:
                    errors.append(f"stage {stage_id}: {exc}")
                    if stage_html:
                        diagnostic = Path(__import__("os").environ.get("RUNNER_TOOL_CACHE", "/tmp")) / "uci-checkpoints/page-diagnostics"
                        diagnostic.mkdir(parents=True, exist_ok=True)
                        (diagnostic / f"{race_id}_{year}_{stage_id}.html").write_text(stage_html)

        parsed_stage_count = pd.to_numeric(race.get("stage_count"), errors="coerce")
        expected_from_snapshot = int(parsed_stage_count) if pd.notna(parsed_stage_count) else 0
        expected_pages = 1 + max(expected_from_snapshot, len(stage_ids)) - len(excluded_used)
        parsed_pages = len(parsed_frames)
        status = "complete" if parsed_pages == expected_pages and not errors else "partial"
        if parsed_frames:
            rider_results = pd.concat([rider_results, *parsed_frames], ignore_index=True)
        status_row = pd.DataFrame(
            [
                {
                    "race_id": race_id,
                    "race_name": race["race_name"],
                    "year": year,
                    "category": race.get("category"),
                    "race_type": race.get("race_type"),
                    "expected_result_pages": expected_pages,
                    "parsed_result_pages": parsed_pages,
                    "missing_result_pages": max(0, expected_pages - parsed_pages),
                    "non_scoring_result_pages": len(excluded_used),
                    "non_scoring_notes": " | ".join(f"{key}: {excluded[key]['reason']} ({excluded[key]['evidence_url']})" for key in excluded_used),
                    "collection_status": status,
                    "error": " | ".join(errors),
                    "checked_at_utc": extracted_at,
                }
            ]
        )
        statuses = pd.concat([statuses, status_row], ignore_index=True)
        _write_csv(rider_results, rider_path, RIDER_RESULT_COLUMNS)
        _write_csv(statuses, status_path, COLLECTION_STATUS_COLUMNS)

    # Reapply current aliases to restored checkpoints as well as newly fetched rows.
    from uci_points_model.race_team_results import normalize_name
    matches = rider_results["team_name"].map(lambda name: team_aliases.get(normalize_name(name), {}))
    rider_results["professional_team_slug"] = matches.map(lambda value: value.get("team_slug"))
    rider_results["professional_team_class"] = matches.map(lambda value: value.get("team_class"))
    _write_csv(rider_results, rider_path, RIDER_RESULT_COLUMNS)
    team_results = aggregate_team_race_points(rider_results)
    team_path = Path(args.team_out)
    team_path.parent.mkdir(parents=True, exist_ok=True)
    team_results.to_csv(team_path, index=False)

    selected_snapshot = pd.read_csv(args.race_snapshot, low_memory=False)
    selected_snapshot = selected_snapshot.loc[
        selected_snapshot["year"].isin(args.years)
        & selected_snapshot["race_id"].isin(races["race_id"])
    ]
    report = validate_team_result_dataset(
        rider_results,
        team_results,
        selected_snapshot,
        statuses,
    )
    report.update(
        {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "rider_output": str(rider_path),
            "team_output": str(team_path),
            "status_output": str(status_path),
        }
    )
    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "reconciliation_failures"}, indent=2))

    if not report["valid"]:
        raise SystemExit("Team-result schema validation failed")
    if report["complete_race_share"] < args.minimum_complete_share:
        raise SystemExit(
            f"Complete race share {report['complete_race_share']:.3f} is below "
            f"minimum {args.minimum_complete_share:.3f}"
        )


if __name__ == "__main__":
    main()
