from __future__ import annotations

from dataclasses import dataclass
from io import StringIO
import os
import threading
import time
from typing import Iterable
from urllib.parse import parse_qs, urljoin, urlparse

import cloudscraper
import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE_URL = "https://firstcycling.com/"
FIRECRAWL_SCRAPE_URL = "https://api.firecrawl.dev/v2/scrape"
TARGET_CATEGORIES = ("1.Pro", "2.Pro", "1.1", "2.1")
PLANNING_CALENDAR_CATEGORIES = ("1.UWT", "2.UWT", "1.Pro", "2.Pro", "1.1", "2.1", "1.2", "2.2")


@dataclass(frozen=True, slots=True)
class RaceCalendarEntry:
    race_id: int
    race_name: str
    category: str
    date_label: str
    month: int
    year: int


class FirstCyclingClient:
    """Small FirstCycling scraper tailored to the UCI points model."""

    def __init__(
        self,
        timeout: int = 45,
        firecrawl_api_key: str | None = None,
        *,
        force_firecrawl: bool = False,
        max_firecrawl_attempts: int = 3,
        firecrawl_delay_seconds: float = 0.0,
    ) -> None:
        self.timeout = timeout
        self.firecrawl_api_key = firecrawl_api_key or os.getenv("FIRECRAWL_API_KEY")
        self.force_firecrawl = force_firecrawl
        self.max_firecrawl_attempts = max(1, max_firecrawl_attempts)
        self.firecrawl_delay_seconds = max(0.0, firecrawl_delay_seconds)
        self._firecrawl_lock = threading.Lock()
        self._last_firecrawl_request_at = 0.0
        self.scraper = cloudscraper.create_scraper(
            browser={"browser": "chrome", "platform": "darwin", "desktop": True}
        )

    def fetch_html(self, path: str, params: dict[str, str | int] | None = None) -> str:
        url = urljoin(BASE_URL, path)
        prepared_url = requests.Request("GET", url, params=params).prepare().url or url
        if self.force_firecrawl:
            if not self.firecrawl_api_key:
                raise ValueError("FIRECRAWL_API_KEY is required when force_firecrawl is enabled")
            return self._fetch_html_via_firecrawl(prepared_url)

        response = self.scraper.get(url, params=params, timeout=self.timeout)
        if response.status_code in {401, 403, 429} and self.firecrawl_api_key:
            return self._fetch_html_via_firecrawl(response.url)
        response.raise_for_status()
        return response.text

    def _fetch_html_via_firecrawl(self, url: str) -> str:
        retryable_statuses = {429, 500, 502, 503, 504}
        last_error: Exception | None = None

        for attempt in range(self.max_firecrawl_attempts):
            self._wait_for_firecrawl_slot()
            response = requests.post(
                FIRECRAWL_SCRAPE_URL,
                headers={
                    "Authorization": f"Bearer {self.firecrawl_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "url": url,
                    "formats": ["rawHtml"],
                    "onlyMainContent": False,
                    "proxy": "enhanced",
                },
                timeout=max(self.timeout, 180),
            )
            status_code = int(getattr(response, "status_code", 200))
            if status_code in retryable_statuses and attempt + 1 < self.max_firecrawl_attempts:
                retry_after = _parse_retry_after(getattr(response, "headers", {}).get("Retry-After"))
                time.sleep(retry_after if retry_after is not None else 2 ** attempt)
                continue

            try:
                response.raise_for_status()
                payload = response.json()
                data = payload.get("data", payload)
                html = data.get("rawHtml") if isinstance(data, dict) else None
                if html:
                    return str(html)
                last_error = ValueError(f"Firecrawl returned no HTML for {url}")
            except Exception as exc:  # noqa: BLE001
                last_error = exc

            if attempt + 1 < self.max_firecrawl_attempts:
                time.sleep(2 ** attempt)

        if last_error is not None:
            raise last_error
        raise ValueError(f"Firecrawl failed to fetch {url}")

    def _wait_for_firecrawl_slot(self) -> None:
        if self.firecrawl_delay_seconds <= 0:
            return

        with self._firecrawl_lock:
            elapsed = time.monotonic() - self._last_firecrawl_request_at
            wait_seconds = self.firecrawl_delay_seconds - elapsed
            if wait_seconds > 0:
                time.sleep(wait_seconds)
            self._last_firecrawl_request_at = time.monotonic()

    def get_calendar_entries(
        self,
        year: int,
        categories: Iterable[str] | None = None,
        months: Iterable[int] | None = None,
    ) -> list[RaceCalendarEntry]:
        selected_categories = set(categories or TARGET_CATEGORIES)
        selected_months = list(months or range(1, 13))
        entries: dict[int, RaceCalendarEntry] = {}

        for month in selected_months:
            html = self.fetch_html("race.php", params={"t": 2, "y": year, "m": f"{month:02d}"})
            soup = BeautifulSoup(html, "html.parser")
            for row in soup.find_all("tr"):
                cols = row.find_all("td")
                if len(cols) < 3:
                    continue

                race_link = next(
                    (
                        link
                        for link in row.find_all("a", href=True)
                        if _extract_race_id(str(link.get("href", ""))) is not None
                    ),
                    None,
                )
                if race_link is None:
                    continue

                race_id = _extract_race_id(str(race_link.get("href", "")))
                if race_id is None:
                    continue

                cell_text = [col.get_text(" ", strip=True) for col in cols]
                category = next(
                    (value for value in cell_text if value in selected_categories),
                    "",
                )
                if not category:
                    continue

                date_label = next(
                    (
                        value
                        for value in cell_text
                        if value and value[0].isdigit() and "." in value
                    ),
                    "",
                )
                entries[race_id] = RaceCalendarEntry(
                    race_id=race_id,
                    race_name=race_link.get_text(" ", strip=True),
                    category=category,
                    date_label=date_label,
                    month=month,
                    year=year,
                )

        return sorted(entries.values(), key=lambda item: (item.year, item.month, item.race_name))

    def build_race_edition_record(self, entry: RaceCalendarEntry) -> dict[str, object]:
        results_html = self.fetch_html("race.php", params={"r": entry.race_id, "y": entry.year})
        startlist_html = self.fetch_html(
            "race.php", params={"r": entry.race_id, "y": entry.year, "k": 9}
        )

        results_soup = BeautifulSoup(results_html, "html.parser")
        startlist_soup = BeautifulSoup(startlist_html, "html.parser")
        results_table = _find_table_with_headers(results_soup, {"Pos", "Rider", "Team", "UCI"})
        startlist_table = _find_table_with_headers(
            startlist_soup, {"BiB", "Rider", "Starts", "Wins", "Podium", "Top 10"}
        )

        if results_table is None:
            raise ValueError(f"Could not find a results table for race {entry.race_id} ({entry.year}).")
        if startlist_table is None:
            raise ValueError(
                f"Could not find an extended startlist table for race {entry.race_id} ({entry.year})."
            )

        results_df = _html_table_to_dataframe(results_table)
        startlist_df = _html_table_to_dataframe(startlist_table)
        gc_results_metrics = _summarize_results(results_df)
        startlist_metrics = _summarize_startlist(startlist_df)
        header = _extract_header_metadata(results_soup)
        race_type = "One-day" if entry.category.startswith("1") else "Stage race"
        stage_metrics = (
            self._summarize_stage_results(entry, results_soup)
            if race_type == "Stage race"
            else _empty_stage_metrics()
        )
        results_metrics = _combine_event_results(gc_results_metrics, stage_metrics)

        return {
            "race_id": entry.race_id,
            "race_name": entry.race_name,
            "year": entry.year,
            "month": entry.month,
            "date_label": entry.date_label,
            "category": entry.category,
            "race_type": race_type,
            "race_country": header["country"],
            "race_subtitle": header["subtitle"],
            **results_metrics,
            **startlist_metrics,
        }

    def _summarize_stage_results(
        self, entry: RaceCalendarEntry, results_soup: BeautifulSoup
    ) -> dict[str, float | int]:
        stage_identifiers = _extract_stage_identifiers(results_soup)
        aggregate = _empty_stage_metrics()
        aggregate["stage_count"] = len(stage_identifiers)

        for stage_identifier in stage_identifiers:
            try:
                stage_html = self.fetch_html(
                    "race.php",
                    params={"r": entry.race_id, "y": entry.year, "e": stage_identifier},
                )
                stage_soup = BeautifulSoup(stage_html, "html.parser")
                stage_table = _find_table_with_headers(
                    stage_soup, {"Pos", "Rider", "Team", "UCI"}
                )
                if stage_table is None:
                    aggregate["stage_pages_missing"] += 1
                    continue

                stage_df = _html_table_to_dataframe(stage_table)
                stage_results = _summarize_results(stage_df)
            except Exception:  # noqa: BLE001
                aggregate["stage_pages_missing"] += 1
                continue

            aggregate["stage_pages_parsed"] += 1
            aggregate["stage_scoring_places"] += stage_results["scoring_places"]
            aggregate["stage_winner_points"] += stage_results["winner_points"]
            aggregate["stage_top10_points"] += stage_results["top10_points"]
            aggregate["stage_total_points"] += stage_results["total_points"]

        return aggregate


def _parse_retry_after(value: object) -> float | None:
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None


def _extract_race_id(href: str) -> int | None:
    parsed = urlparse(href)
    if parsed.path.rstrip("/").rsplit("/", 1)[-1] != "race.php":
        return None
    params = parse_qs(parsed.query)
    race_id = params.get("r", [None])[0]
    return int(race_id) if race_id and race_id.isdigit() else None


def _find_table_with_headers(
    soup: BeautifulSoup, required_headers: set[str]
) -> BeautifulSoup | None:
    for table in soup.find_all("table"):
        headers = {th.get_text(" ", strip=True) for th in table.find_all("th")}
        if required_headers.issubset(headers):
            return table
    return None


def _html_table_to_dataframe(table: BeautifulSoup) -> pd.DataFrame:
    frame = pd.read_html(StringIO(str(table)), decimal=",")[0]
    frame = frame.dropna(how="all", axis=1)
    return frame


def _extract_header_metadata(soup: BeautifulSoup) -> dict[str, str]:
    subtitle = ""
    country = ""
    heading = soup.find("h2")
    if heading:
        subtitle = heading.get_text(" ", strip=True)
        parts = [part.strip() for part in subtitle.split(",") if part.strip()]
        if parts:
            country = parts[-1]
    return {"subtitle": subtitle, "country": country}


def _extract_stage_identifiers(soup: BeautifulSoup) -> list[str]:
    stage_select = soup.find("select", attrs={"name": "e"})
    if stage_select is None:
        return []

    stage_identifiers: list[str] = []
    seen: set[str] = set()
    for option in stage_select.find_all("option"):
        value = str(option.get("value", "")).strip()
        if not value or value in seen:
            continue
        stage_identifiers.append(value)
        seen.add(value)

    return stage_identifiers


def _table_column(frame: pd.DataFrame, column_name: str) -> pd.Series:
    """Return a table column across flat, duplicate, or multi-level HTML headers."""
    values: object | None = frame.get(column_name)
    if values is None:
        for candidate in frame.columns:
            labels = candidate if isinstance(candidate, tuple) else (candidate,)
            normalized = [str(label).strip() for label in labels]
            if any(
                label == column_name or label.startswith(f"{column_name}.")
                for label in normalized
            ):
                values = frame.loc[:, candidate]
                break

    if values is None:
        return pd.Series(0.0, index=frame.index, dtype=float)
    if isinstance(values, pd.DataFrame):
        values = values.iloc[:, -1]
    if isinstance(values, pd.Series):
        return values
    return pd.Series(values, index=frame.index)


def _summarize_results(results_df: pd.DataFrame) -> dict[str, float | int]:
    uci_points = pd.to_numeric(_table_column(results_df, "UCI"), errors="coerce").fillna(0)
    finishers = int(len(results_df))
    scoring_places = int((uci_points > 0).sum())

    return {
        "finishers": finishers,
        "scoring_places": scoring_places,
        "winner_points": float(uci_points.iloc[0]) if finishers else 0.0,
        "top10_points": float(uci_points.head(10).sum()),
        "total_points": float(uci_points.sum()),
    }


def _empty_stage_metrics() -> dict[str, float | int]:
    return {
        "stage_count": 0,
        "stage_pages_parsed": 0,
        "stage_pages_missing": 0,
        "stage_scoring_places": 0,
        "stage_winner_points": 0.0,
        "stage_top10_points": 0.0,
        "stage_total_points": 0.0,
    }


def _combine_event_results(
    gc_results_metrics: dict[str, float | int], stage_metrics: dict[str, float | int]
) -> dict[str, float | int]:
    gc_total_points = float(gc_results_metrics["total_points"])
    stage_total_points = float(stage_metrics["stage_total_points"])
    event_total_points = gc_total_points + stage_total_points

    gc_top10_points = float(gc_results_metrics["top10_points"])
    stage_top10_points = float(stage_metrics["stage_top10_points"])

    return {
        "finishers": int(gc_results_metrics["finishers"]),
        "scoring_places": int(gc_results_metrics["scoring_places"]) + int(stage_metrics["stage_scoring_places"]),
        "winner_points": float(gc_results_metrics["winner_points"])
        + float(stage_metrics["stage_winner_points"]),
        "top10_points": gc_top10_points + stage_top10_points,
        "total_points": event_total_points,
        "gc_scoring_places": int(gc_results_metrics["scoring_places"]),
        "gc_winner_points": float(gc_results_metrics["winner_points"]),
        "gc_top10_points": gc_top10_points,
        "gc_total_points": gc_total_points,
        "stage_count": int(stage_metrics["stage_count"]),
        "stage_pages_parsed": int(stage_metrics["stage_pages_parsed"]),
        "stage_pages_missing": int(stage_metrics["stage_pages_missing"]),
        "stage_scoring_places": int(stage_metrics["stage_scoring_places"]),
        "stage_winner_points": float(stage_metrics["stage_winner_points"]),
        "stage_top10_points": stage_top10_points,
        "stage_total_points": stage_total_points,
        "gc_points_share": (gc_total_points / event_total_points) if event_total_points else 0.0,
        "stage_points_share": (stage_total_points / event_total_points) if event_total_points else 0.0,
    }


def _summarize_startlist(startlist_df: pd.DataFrame) -> dict[str, float | int]:
    numeric_columns = ["Starts", "Wins", "Podium", "Top 10"]
    metrics_df = pd.DataFrame(
        {
            column: pd.to_numeric(
                _table_column(startlist_df, column), errors="coerce"
            ).fillna(0)
            for column in numeric_columns
        },
        index=startlist_df.index,
    )

    metrics_df["podium_only"] = (metrics_df["Podium"] - metrics_df["Wins"]).clip(lower=0)
    metrics_df["top10_only"] = (metrics_df["Top 10"] - metrics_df["Podium"]).clip(lower=0)
    metrics_df["form_score"] = (
        (5.0 * metrics_df["Wins"])
        + (2.0 * metrics_df["podium_only"])
        + (1.0 * metrics_df["top10_only"])
        + (0.1 * metrics_df["Starts"])
    )

    ordered_scores = metrics_df["form_score"].sort_values(ascending=False).reset_index(drop=True)
    top_10_scores = ordered_scores.head(10)
    startlist_size = int(len(metrics_df))

    return {
        "startlist_size": startlist_size,
        "experienced_riders": int((metrics_df["form_score"] > 0).sum()),
        "total_startlist_starts": float(metrics_df["Starts"].sum()),
        "total_startlist_wins": float(metrics_df["Wins"].sum()),
        "total_startlist_podiums": float(metrics_df["Podium"].sum()),
        "total_startlist_top10s": float(metrics_df["Top 10"].sum()),
        "total_field_form": float(metrics_df["form_score"].sum()),
        "top10_field_form": float(top_10_scores.sum()),
        "avg_top10_field_form": float(top_10_scores.mean()) if not top_10_scores.empty else 0.0,
    }
