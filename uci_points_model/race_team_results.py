from __future__ import annotations

import csv
import math
from datetime import datetime, timezone
from pathlib import Path
import re
import unicodedata
from typing import Any, Iterable
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup
import pandas as pd


RIDER_RESULT_COLUMNS = [
    "race_id",
    "race_name",
    "year",
    "category",
    "race_type",
    "result_scope",
    "stage_id",
    "position",
    "finish_order",
    "finish_status",
    "rider_name",
    "rider_id",
    "team_name",
    "source_team_key",
    "professional_team_slug",
    "professional_team_class",
    "uci_points",
    "source_url",
    "extracted_at_utc",
]

TEAM_RACE_COLUMNS = [
    "race_id",
    "race_name",
    "year",
    "category",
    "race_type",
    "team_name",
    "source_team_key",
    "professional_team_slug",
    "professional_team_class",
    "actual_points",
    "gc_points",
    "stage_points",
    "rider_count",
    "scoring_rider_count",
    "result_row_count",
    "source_page_count",
    "is_professional_team_2026",
]

COLLECTION_STATUS_COLUMNS = [
    "race_id",
    "race_name",
    "year",
    "category",
    "race_type",
    "expected_result_pages",
    "parsed_result_pages",
    "missing_result_pages",
    "non_scoring_result_pages",
    "non_scoring_notes",
    "collection_status",
    "error",
    "checked_at_utc",
]


def normalize_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    ascii_text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^a-z0-9]", "", ascii_text.casefold()).replace("team", "")


def slugify(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    ascii_text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.casefold()).strip("-")


def load_professional_team_aliases(path: str | Path) -> dict[str, dict[str, str]]:
    aliases: dict[str, dict[str, str]] = {}
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if str(row.get("enabled") or "true").strip().casefold() in {"0", "false", "no", "off"}:
                continue
            names = [row.get("team_name") or ""]
            names.extend(str(row.get("aliases") or "").split(";"))
            payload = {
                "team_slug": str(row.get("team_slug") or ""),
                "team_class": str(row.get("team_class") or ""),
                "team_name": str(row.get("team_name") or ""),
            }
            for name in names:
                normalized = normalize_name(name)
                if normalized:
                    aliases[normalized] = payload
    return aliases


def parse_result_rows(
    html: str,
    *,
    race: dict[str, Any],
    result_scope: str,
    stage_id: str,
    source_url: str,
    team_aliases: dict[str, dict[str, str]] | None = None,
    extracted_at_utc: str | None = None,
) -> pd.DataFrame:
    soup = BeautifulSoup(html, "html.parser")
    table = _find_result_table(soup)
    if table is None:
        raise ValueError(f"Could not find results table for {source_url}")

    headers = [cell.get_text(" ", strip=True) for cell in table.find_all("th")]
    header_index = {_normalize_header(value): index for index, value in enumerate(headers)}
    required = {"pos", "rider", "team", "uci"}
    if not required.issubset(header_index):
        raise ValueError(f"Results table has unsupported headers: {headers}")

    aliases = team_aliases or {}
    extracted_at = extracted_at_utc or datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows: list[dict[str, Any]] = []
    for tr in table.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) <= max(header_index.values(), default=-1):
            continue
        position = cells[header_index["pos"]].get_text(" ", strip=True)
        rider_cell = cells[header_index["rider"]]
        team_cell = cells[header_index["team"]]
        rider_name = rider_cell.get_text(" ", strip=True)
        team_name = team_cell.get_text(" ", strip=True)
        if not rider_name or not team_name:
            continue

        rider_link = rider_cell.find("a", href=True)
        team_link = team_cell.find("a", href=True)
        rider_id = _link_identifier(str(rider_link.get("href", "")), expected_page="rider.php") if rider_link else None
        source_team_key = (
            _link_identifier(str(team_link.get("href", "")), expected_page="team.php") if team_link else None
        )
        normalized_team = normalize_name(team_name)
        matched_team = aliases.get(normalized_team, {})
        uci_points = _parse_number(cells[header_index["uci"]].get_text(" ", strip=True))
        finish_order = int(position) if position.isdigit() else None
        finish_status = "finished" if finish_order is not None else (position.casefold() or "unknown")

        rows.append(
            {
                "race_id": int(race["race_id"]),
                "race_name": str(race["race_name"]),
                "year": int(race["year"]),
                "category": str(race.get("category") or ""),
                "race_type": str(race.get("race_type") or ""),
                "result_scope": result_scope,
                "stage_id": stage_id,
                "position": position,
                "finish_order": finish_order,
                "finish_status": finish_status,
                "rider_name": rider_name,
                "rider_id": rider_id,
                "team_name": team_name,
                "source_team_key": source_team_key,
                "professional_team_slug": matched_team.get("team_slug"),
                "professional_team_class": matched_team.get("team_class"),
                "uci_points": uci_points,
                "source_url": source_url,
                "extracted_at_utc": extracted_at,
            }
        )
    if not rows:
        raise ValueError(f"Results table contained no rider rows for {source_url}")
    return pd.DataFrame(rows, columns=RIDER_RESULT_COLUMNS)


def aggregate_team_race_points(rider_results: pd.DataFrame) -> pd.DataFrame:
    if rider_results.empty:
        return pd.DataFrame(columns=TEAM_RACE_COLUMNS)
    data = rider_results.copy()
    data["uci_points"] = pd.to_numeric(data["uci_points"], errors="raise")
    if not data["uci_points"].map(lambda value: pd.notna(value) and math.isfinite(value)).all():
        raise ValueError("UCI points must be finite numbers")
    data["team_group_key"] = data["source_team_key"].fillna("").astype(str)
    missing_key = data["team_group_key"].eq("")
    data.loc[missing_key, "team_group_key"] = data.loc[missing_key, "team_name"].map(normalize_name)
    data["gc_component"] = data["uci_points"].where(data["result_scope"].isin(["race", "gc"]), 0.0)
    data["stage_component"] = data["uci_points"].where(data["result_scope"].eq("stage"), 0.0)
    data["scoring_rider"] = data["rider_id"].fillna(data["rider_name"]).where(data["uci_points"] > 0)
    data["rider_key"] = data["rider_id"].fillna(data["rider_name"])

    group_columns = ["race_id", "year", "team_group_key"]
    grouped = data.groupby(group_columns, dropna=False, sort=True)
    summary = grouped.agg(
        race_name=("race_name", "first"),
        category=("category", "first"),
        race_type=("race_type", "first"),
        team_name=("team_name", "first"),
        source_team_key=("source_team_key", "first"),
        professional_team_slug=("professional_team_slug", "first"),
        professional_team_class=("professional_team_class", "first"),
        actual_points=("uci_points", "sum"),
        gc_points=("gc_component", "sum"),
        stage_points=("stage_component", "sum"),
        rider_count=("rider_key", "nunique"),
        scoring_rider_count=("scoring_rider", "nunique"),
        result_row_count=("rider_key", "size"),
        source_page_count=("source_url", "nunique"),
    ).reset_index()
    summary["is_professional_team_2026"] = summary["professional_team_slug"].notna()
    return summary[TEAM_RACE_COLUMNS].sort_values(
        ["year", "race_id", "actual_points", "team_name"],
        ascending=[True, True, False, True],
    ).reset_index(drop=True)


def validate_team_result_dataset(
    rider_results: pd.DataFrame,
    team_results: pd.DataFrame,
    race_snapshot: pd.DataFrame,
    collection_status: pd.DataFrame,
) -> dict[str, Any]:
    missing_rider_columns = [column for column in RIDER_RESULT_COLUMNS if column not in rider_results.columns]
    missing_team_columns = [column for column in TEAM_RACE_COLUMNS if column not in team_results.columns]
    duplicate_key_columns = ["race_id", "year", "stage_id", "rider_id", "rider_name", "team_name"]
    duplicate_count = (
        int(rider_results.duplicated(duplicate_key_columns).sum())
        if not rider_results.empty and not missing_rider_columns
        else 0
    )
    points = pd.to_numeric(rider_results.get("uci_points"), errors="coerce")
    invalid_point_count = int((~points.map(lambda value: pd.notna(value) and math.isfinite(value))).sum()) if points is not None else len(rider_results)
    negative_point_count = int((points < 0).sum()) if points is not None else 0

    expected = race_snapshot[["race_id", "year", "total_points"]].copy()
    observed = (
        team_results.groupby(["race_id", "year"], as_index=False)["actual_points"].sum()
        if not team_results.empty
        else pd.DataFrame(columns=["race_id", "year", "actual_points"])
    )
    reconciliation = expected.merge(observed, on=["race_id", "year"], how="left")
    reconciliation["actual_points"] = pd.to_numeric(reconciliation["actual_points"], errors="coerce")
    reconciliation["total_points"] = pd.to_numeric(reconciliation["total_points"], errors="coerce")
    reconciliation["gap"] = reconciliation["actual_points"] - reconciliation["total_points"]
    compared = reconciliation["actual_points"].notna()
    reconciled = compared & reconciliation["gap"].abs().le(0.01)

    complete_races = int(collection_status.get("collection_status", pd.Series(dtype=str)).eq("complete").sum())
    requested_races = int(len(collection_status))
    report = {
        "rider_result_row_count": int(len(rider_results)),
        "team_race_row_count": int(len(team_results)),
        "requested_race_count": requested_races,
        "complete_race_count": complete_races,
        "complete_race_share": (complete_races / requested_races) if requested_races else 0.0,
        "professional_team_count_matched": int(
            team_results["professional_team_slug"].dropna().nunique()
        ) if not team_results.empty and "professional_team_slug" in team_results else 0,
        "worldteam_count_matched": int(
            team_results.loc[team_results["professional_team_class"].eq("WT"), "professional_team_slug"].nunique()
        ) if not team_results.empty and "professional_team_class" in team_results else 0,
        "proteam_count_matched": int(
            team_results.loc[team_results["professional_team_class"].eq("PRT"), "professional_team_slug"].nunique()
        ) if not team_results.empty and "professional_team_class" in team_results else 0,
        "missing_rider_columns": missing_rider_columns,
        "missing_team_columns": missing_team_columns,
        "duplicate_result_key_count": duplicate_count,
        "invalid_point_count": invalid_point_count,
        "negative_point_count": negative_point_count,
        "race_points_compared_count": int(compared.sum()),
        "race_points_reconciled_count": int(reconciled.sum()),
        "race_points_reconciled_share": float(reconciled.sum() / compared.sum()) if compared.any() else 0.0,
        "race_points_absolute_gap": round(float(reconciliation.loc[compared, "gap"].abs().sum()), 3),
        "reconciliation_failures": reconciliation.loc[compared & ~reconciled].to_dict(orient="records"),
    }
    report["valid"] = not (
        missing_rider_columns or missing_team_columns or duplicate_count or invalid_point_count
        or rider_results.empty or not compared.all() or not reconciled.all()
    )
    return report


def _normalize_header(value: object) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())
    aliases = {"position": "pos", "ucipoints": "uci"}
    return aliases.get(normalized, normalized)


def _find_result_table(soup: BeautifulSoup) -> Any | None:
    for table in soup.find_all("table"):
        headers = {_normalize_header(th.get_text(" ", strip=True)) for th in table.find_all("th")}
        if {"pos", "rider", "team", "uci"}.issubset(headers):
            return table
    return None


def _link_identifier(href: str, *, expected_page: str) -> str | None:
    parsed = urlparse(href)
    if parsed.path.rstrip("/").rsplit("/", 1)[-1] != expected_page:
        return None
    params = parse_qs(parsed.query)
    for key in ("r", "team", "id", "l"):
        value = params.get(key, [None])[0]
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _parse_number(value: object) -> float:
    normalized = str(value or "").replace("\u2212", "-").replace("\xa0", " ").replace(" ", "").replace(",", ".")
    if not normalized:
        return 0.0  # A blank source cell means no points awarded.
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", normalized):
        raise ValueError(f"Malformed UCI points cell: {value!r}")
    return float(normalized)
