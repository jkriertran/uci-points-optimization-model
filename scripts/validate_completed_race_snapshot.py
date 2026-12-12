from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

REQUIRED_YEARS = tuple(range(2021, 2027))
CORE_COLUMNS = (
    "race_id",
    "race_name",
    "year",
    "category",
    "race_type",
    "top10_points",
    "winner_points",
    "startlist_size",
    "top10_field_form",
    "total_field_form",
    "finish_rate",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate and publish the 2021-2026 race snapshot.")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--combined-out", required=True)
    parser.add_argument("--training-out", required=True)
    parser.add_argument("--holdout-out", required=True)
    parser.add_argument("--report-out", required=True)
    parser.add_argument("--minimum-rows-per-year", type=int, default=80)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    candidate = pd.read_csv(args.candidate)

    missing_columns = sorted(set(CORE_COLUMNS) - set(candidate.columns))
    if missing_columns:
        raise SystemExit(f"Missing required columns: {missing_columns}")

    actual_years = tuple(sorted(int(year) for year in candidate["year"].unique()))
    if actual_years != REQUIRED_YEARS:
        raise SystemExit(f"Expected years {REQUIRED_YEARS}, found {actual_years}")

    year_counts = candidate.groupby("year").size().astype(int).to_dict()
    sparse_years = {
        int(year): int(count)
        for year, count in year_counts.items()
        if count < args.minimum_rows_per_year
    }
    if sparse_years:
        raise SystemExit(f"Years below minimum row count: {sparse_years}")

    duplicate_count = int(
        candidate.duplicated(subset=["race_id", "year", "category"], keep=False).sum()
    )
    if duplicate_count:
        raise SystemExit(f"Found {duplicate_count} duplicate race/year/category rows")

    null_counts = candidate[list(CORE_COLUMNS)].isna().sum()
    null_counts = {column: int(count) for column, count in null_counts.items() if count}
    if null_counts:
        raise SystemExit(f"Core columns contain nulls: {null_counts}")

    if (candidate["startlist_size"] <= 0).any():
        raise SystemExit("At least one race has an empty startlist")
    if (candidate["top10_field_form"] <= 0).any():
        raise SystemExit("At least one race has zero top-10 field form")

    stage_rows = candidate[candidate["race_type"] == "Stage race"]
    missing_stage_pages = int(stage_rows["stage_pages_missing"].sum())
    total_stage_pages = int(stage_rows["stage_count"].sum())
    missing_stage_rate = (
        missing_stage_pages / total_stage_pages if total_stage_pages else 0.0
    )
    if missing_stage_rate > 0.10:
        raise SystemExit(
            f"Missing stage-page rate {missing_stage_rate:.2%} exceeds 10% threshold"
        )

    candidate = candidate.sort_values(["year", "month", "race_name"]).reset_index(drop=True)
    training = candidate[candidate["year"] <= 2025].copy()
    holdout = candidate[candidate["year"] == 2026].copy()

    outputs = {
        args.combined_out: candidate,
        args.training_out: training,
        args.holdout_out: holdout,
    }
    for output_path, frame in outputs.items():
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False)

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_path": args.candidate,
        "row_count": int(len(candidate)),
        "training_row_count": int(len(training)),
        "holdout_row_count": int(len(holdout)),
        "year_counts": {str(year): count for year, count in sorted(year_counts.items())},
        "duplicate_key_rows": duplicate_count,
        "missing_stage_pages": missing_stage_pages,
        "total_stage_pages": total_stage_pages,
        "missing_stage_page_rate": missing_stage_rate,
        "core_null_counts": null_counts,
    }
    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
