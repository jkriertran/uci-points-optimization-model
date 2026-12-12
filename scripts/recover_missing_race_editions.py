from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from uci_points_model.data import ensure_dataset_schema
from uci_points_model.fc_client import FirstCyclingClient, RaceCalendarEntry, TARGET_CATEGORIES


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Retry race editions missing from a completed snapshot through Firecrawl."
    )
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--candidate-out", required=True)
    parser.add_argument("--report-out", required=True)
    parser.add_argument("--years", nargs="+", type=int, default=list(range(2021, 2027)))
    parser.add_argument("--expected-missing", type=int, default=None)
    parser.add_argument("--minimum-recovered", type=int, default=1)
    parser.add_argument("--delay-seconds", type=float, default=2.0)
    parser.add_argument("--attempts", type=int, default=3)
    return parser.parse_args()


def _key_from_entry(entry: RaceCalendarEntry) -> tuple[int, int]:
    return entry.race_id, entry.year


def _key_from_row(row: pd.Series) -> tuple[int, int]:
    return int(row["race_id"]), int(row["year"])


def _finalize_records(records: list[dict[str, object]]) -> pd.DataFrame:
    frame = ensure_dataset_schema(pd.DataFrame(records))
    frame["finish_rate"] = frame["finishers"] / frame["startlist_size"].replace(0, pd.NA)
    frame["points_per_top10_form"] = frame["top10_points"] / frame[
        "top10_field_form"
    ].replace(0, pd.NA)
    frame["points_per_total_form"] = frame["total_points"] / frame[
        "total_field_form"
    ].replace(0, pd.NA)
    return frame.fillna(0)


def main() -> None:
    args = parse_args()
    existing = ensure_dataset_schema(pd.read_csv(args.snapshot))
    existing_keys = {_key_from_row(row) for _, row in existing.iterrows()}

    client = FirstCyclingClient(
        force_firecrawl=True,
        max_firecrawl_attempts=args.attempts,
        firecrawl_delay_seconds=args.delay_seconds,
    )

    discovered: list[RaceCalendarEntry] = []
    for year in sorted(set(args.years)):
        year_entries = client.get_calendar_entries(
            year=year,
            categories=TARGET_CATEGORIES,
        )
        print(f"Discovered {len(year_entries)} target race editions for {year}.", flush=True)
        discovered.extend(year_entries)

    missing = [
        entry for entry in discovered if _key_from_entry(entry) not in existing_keys
    ]
    if args.expected_missing is not None and len(missing) != args.expected_missing:
        raise SystemExit(
            f"Expected {args.expected_missing} missing race editions, found {len(missing)}"
        )

    recovered_records: list[dict[str, object]] = []
    recovered_entries: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []

    for index, entry in enumerate(missing, start=1):
        print(
            f"[{index}/{len(missing)}] Retrying {entry.race_name} ({entry.year}) via Firecrawl.",
            flush=True,
        )
        try:
            recovered_records.append(client.build_race_edition_record(entry))
            recovered_entries.append(asdict(entry))
        except Exception as exc:  # noqa: BLE001
            failures.append({**asdict(entry), "error": str(exc)})
            print(f"  Failed: {exc}", flush=True)

    successful_keys = {
        (int(record["race_id"]), int(record["year"])) for record in recovered_records
    }
    base = existing[
        ~existing.apply(lambda row: _key_from_row(row) in successful_keys, axis=1)
    ].copy()
    if recovered_records:
        recovered = _finalize_records(recovered_records)
        candidate = pd.concat([base, recovered], ignore_index=True, sort=False)
    else:
        candidate = base

    candidate = ensure_dataset_schema(candidate)
    candidate = candidate.sort_values(["year", "month", "race_name"]).reset_index(drop=True)
    candidate_path = Path(args.candidate_out)
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    candidate.to_csv(candidate_path, index=False)

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "snapshot_path": args.snapshot,
        "candidate_path": args.candidate_out,
        "rows_before": int(len(existing)),
        "rows_after": int(len(candidate)),
        "discovered_race_editions": int(len(discovered)),
        "missing_race_editions": int(len(missing)),
        "recovered_race_editions": int(len(recovered_records)),
        "failed_race_editions": int(len(failures)),
        "recovered": recovered_entries,
        "failures": failures,
    }
    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key not in {"recovered", "failures"}}, indent=2))

    if len(recovered_records) < args.minimum_recovered:
        raise SystemExit(
            f"Recovered {len(recovered_records)} races; minimum is {args.minimum_recovered}"
        )


if __name__ == "__main__":
    main()
