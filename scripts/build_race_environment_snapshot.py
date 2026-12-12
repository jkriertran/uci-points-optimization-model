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
from uci_points_model.race_environment import (
    FirecrawlRaceEnvironmentClient,
    OpenMeteoClient,
    RACE_ENVIRONMENT_COLUMNS,
    STAGE_ENVIRONMENT_COLUMNS,
    aggregate_race_environment,
    build_firstcycling_url,
    date_label_to_iso,
    enrich_weather,
    merge_course_extractions,
    normalize_extraction,
    validate_stage_environment,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build stage- and race-level parcours and historical weather snapshots."
    )
    parser.add_argument("--race-snapshot", default="data/race_editions_snapshot.csv")
    parser.add_argument("--stage-out", default="data/race_stage_environment_snapshot.csv")
    parser.add_argument("--race-out", default="data/race_environment_snapshot.csv")
    parser.add_argument("--report-out", default="data/race_environment_validation.json")
    parser.add_argument("--years", nargs="+", type=int)
    parser.add_argument("--race-ids", nargs="+", type=int)
    parser.add_argument("--max-races", type=int)
    parser.add_argument("--max-stages-per-race", type=int)
    parser.add_argument("--delay-seconds", type=float, default=2.0)
    parser.add_argument("--no-weather", action="store_true")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def _race_rows(args: argparse.Namespace) -> list[dict[str, Any]]:
    races = pd.read_csv(args.race_snapshot, low_memory=False)
    if args.years:
        races = races.loc[races["year"].isin(args.years)]
    if args.race_ids:
        races = races.loc[races["race_id"].isin(args.race_ids)]
    races = races.sort_values(["year", "month", "race_name", "race_id"])
    if args.max_races is not None:
        races = races.head(max(0, args.max_races))
    return races.to_dict(orient="records")


def _load_existing(path: Path, resume: bool) -> list[dict[str, Any]]:
    if not resume or not path.exists():
        return []
    return pd.read_csv(path, low_memory=False).to_dict(orient="records")


def _write_stage_checkpoint(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    for column in STAGE_ENVIRONMENT_COLUMNS:
        if column not in frame.columns:
            frame[column] = pd.NA
    frame = frame[STAGE_ENVIRONMENT_COLUMNS].drop_duplicates(
        ["race_id", "year", "stage_id"], keep="last"
    )
    frame.to_csv(path, index=False)


def _stage_ids_for_race(
    race: dict[str, Any],
    html_client: FirstCyclingClient,
    max_stages_per_race: int | None,
) -> list[str]:
    if str(race.get("race_type")) != "Stage race":
        return ["race"]
    html = html_client.fetch_html(
        "race.php", params={"r": int(race["race_id"]), "y": int(race["year"])}
    )
    stage_ids = _extract_stage_identifiers(BeautifulSoup(html, "html.parser"))
    if max_stages_per_race is not None:
        stage_ids = stage_ids[: max(0, max_stages_per_race)]
    return stage_ids or ["race"]


def main() -> None:
    args = parse_args()
    stage_path = Path(args.stage_out)
    stage_rows = _load_existing(stage_path, args.resume)
    completed_keys = {
        (int(row["race_id"]), int(row["year"]), str(row["stage_id"]))
        for row in stage_rows
        if pd.notna(row.get("race_id")) and pd.notna(row.get("year")) and pd.notna(row.get("stage_id"))
    }
    errors: list[dict[str, Any]] = []
    firecrawl = FirecrawlRaceEnvironmentClient(delay_seconds=args.delay_seconds)
    html_client = FirstCyclingClient(
        force_firecrawl=True,
        firecrawl_delay_seconds=args.delay_seconds,
    )
    weather_client = OpenMeteoClient()

    races = _race_rows(args)
    for race_index, race in enumerate(races, start=1):
        race_id = int(race["race_id"])
        year = int(race["year"])
        print(f"[{race_index}/{len(races)}] {year} {race_id} {race['race_name']}", flush=True)
        try:
            stage_ids = _stage_ids_for_race(race, html_client, args.max_stages_per_race)
        except Exception as exc:  # noqa: BLE001
            stage_ids = ["race"]
            errors.append(
                {
                    "race_id": race_id,
                    "year": year,
                    "stage_id": "discovery",
                    "error": str(exc),
                }
            )

        for stage_id in stage_ids:
            key = (race_id, year, str(stage_id))
            if key in completed_keys:
                continue
            url = build_firstcycling_url(
                race_id,
                year,
                None if stage_id == "race" else str(stage_id),
            )
            try:
                raw = firecrawl.extract(url)
                initial_record = normalize_extraction(
                    raw,
                    race=race,
                    stage_id=str(stage_id),
                    source_url=url,
                )
                if initial_record.get("parcours_class") == "unknown":
                    try:
                        fallback_url = firecrawl.discover_procyclingstats_url(
                            str(race["race_name"]), year, str(stage_id)
                        )
                        if fallback_url:
                            fallback = firecrawl.extract(fallback_url)
                            raw = merge_course_extractions(
                                raw,
                                fallback,
                                fallback_url=fallback_url,
                            )
                            url = f"{url}; {fallback_url}"
                    except Exception as exc:  # noqa: BLE001
                        errors.append(
                            {
                                "race_id": race_id,
                                "year": year,
                                "stage_id": str(stage_id),
                                "error_type": "parcours_fallback",
                                "error": str(exc),
                            }
                        )
                record = normalize_extraction(
                    raw,
                    race=race,
                    stage_id=str(stage_id),
                    source_url=url,
                )
                if not record.get("race_date") and stage_id == "race":
                    record["race_date"] = date_label_to_iso(race.get("date_label"), year)
                if not args.no_weather:
                    try:
                        record = enrich_weather(
                            record,
                            weather_client,
                            country=str(race.get("race_country") or "") or None,
                        )
                    except Exception as exc:  # noqa: BLE001
                        record["weather_confidence"] = "missing"
                        record["weather_source"] = None
                        errors.append(
                            {
                                "race_id": race_id,
                                "year": year,
                                "stage_id": str(stage_id),
                                "error_type": "weather",
                                "error": str(exc),
                            }
                        )
                stage_rows.append(record)
                completed_keys.add(key)
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    {
                        "race_id": race_id,
                        "year": year,
                        "stage_id": str(stage_id),
                        "error_type": "parcours",
                        "error": str(exc),
                    }
                )
        _write_stage_checkpoint(stage_rows, stage_path)

    stage_df = pd.read_csv(stage_path, low_memory=False) if stage_path.exists() else pd.DataFrame()
    report = validate_stage_environment(stage_df)
    expected = {(int(r['race_id']), int(r['year'])) for r in races}
    observed = set(zip(stage_df.get('race_id', []), stage_df.get('year', [])))
    report['missing_race_editions'] = sorted(expected - observed)
    report['valid'] = report['valid'] and not report['missing_race_editions'] and not errors
    race_df = aggregate_race_environment(stage_df)
    race_path = Path(args.race_out)
    race_path.parent.mkdir(parents=True, exist_ok=True)
    race_df.to_csv(race_path, index=False)

    report.update(
        {
            "race_row_count": int(len(race_df)),
            "requested_race_count": len(races),
            "error_count": len(errors),
            "errors": errors,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stage_output": str(stage_path),
            "race_output": str(race_path),
        }
    )
    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "errors"}, indent=2))
    if not report["valid"]:
        raise SystemExit("Race-environment validation failed")


if __name__ == "__main__":
    main()
