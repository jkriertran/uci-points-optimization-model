from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from uci_points_model.pcs_client import CURRENT_SCOPE, ProCyclingStatsClient
from uci_points_model.proteam_risk import build_proteam_risk_dataset


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a current UCI rider-contribution snapshot for all 2026 professional teams."
    )
    parser.add_argument("--manifest", default="config/professional_teams_2026.csv")
    parser.add_argument("--out", default="data/professional_team_ranking_2026.csv")
    args = parser.parse_args()

    client = ProCyclingStatsClient(manifest_path=args.manifest)
    dataset = build_proteam_risk_dataset(
        scope=CURRENT_SCOPE,
        team_classes=("WT", "PRT"),
        client=client,
    )
    expected_team_count = 34
    actual_team_count = int(dataset["team_slug"].nunique()) if not dataset.empty else 0
    if actual_team_count != expected_team_count:
        raise RuntimeError(
            f"Expected {expected_team_count} professional teams, found {actual_team_count}."
        )
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    dataset.to_csv(path, index=False)
    print(
        {
            "rows": len(dataset),
            "teams": actual_team_count,
            "worldteams": int(dataset.loc[dataset["team_class"].eq("WT"), "team_slug"].nunique()),
            "proteams": int(dataset.loc[dataset["team_class"].eq("PRT"), "team_slug"].nunique()),
            "out": str(path),
        }
    )


if __name__ == "__main__":
    main()
