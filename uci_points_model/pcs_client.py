from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.procyclingstats.com/"
UCI_BASE_URL = "https://dataride.uci.ch/iframe/"
UCI_RANKING_ID = 238
UCI_DISCIPLINE_ID = 10
UCI_CATEGORY_ID = 22
UCI_GROUP_ID = 1
UCI_RANKING_TYPE_ID = 2
UCI_RACE_TYPE_ID = 0
UCI_SEASON_YEAR = 2026
TRACKED_PROTEAMS_MANIFEST = Path(__file__).resolve().parent.parent / "config" / "tracked_proteams_2026.csv"
CURRENT_SCOPE = "current"
CYCLE_SCOPE = "cycle_2026_2028"
CURRENT_SCOPE_LABEL = "Current season"
CYCLE_SCOPE_LABEL = "2026-2028 license cycle"
CYCLE_LABEL = "2026-2028"

SCOPE_CONFIG: dict[str, dict[str, str]] = {
    CURRENT_SCOPE: {
        "ranking_path": "rankings/me/uci-teams",
        "breakdown_suffix": "results/uci-world-teams",
        "breakdown_label": "UCI World teams",
        "scope_label": CURRENT_SCOPE_LABEL,
        "cycle_label": "",
    },
    CYCLE_SCOPE: {
        "ranking_path": "rankings/ranking-2026-2028",
        "breakdown_suffix": "results/ranking-2026-2028",
        "breakdown_label": "UCI Teams (2026-2028)",
        "scope_label": CYCLE_SCOPE_LABEL,
        "cycle_label": CYCLE_LABEL,
    },
}


@dataclass(frozen=True, slots=True)
class TeamRankingEntry:
    team_rank: int
    team_name: str
    team_slug: str
    team_class: str
    ranking_points: float
    team_path: str
    breakdown_path: str


@dataclass(frozen=True, slots=True)
class TeamBreakdown:
    rows: list[dict[str, Any]]
    total_counted_points: float
    sanction_points_total: float
    source_url: str


class ProCyclingStatsClient:
    """Official UCI DataRide client for tracked ProTeam rankings.

    PCS began serving a Cloudflare managed challenge to every automated request
    in November 2026. DataRide exposes the same official team ranking and rider
    contribution data without relying on a browser challenge.
    """

    def __init__(self, timeout: int = 30, manifest_path: str | Path = TRACKED_PROTEAMS_MANIFEST) -> None:
        self.timeout = timeout
        self.manifest_path = Path(manifest_path)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0 Safari/537.36",
                "Referer": f"{UCI_BASE_URL}RankingDetails/{UCI_RANKING_ID}",
            }
        )
        self._context: dict[str, int] | None = None

    def fetch_html(self, path: str) -> str:
        """Retained for callers that still need an arbitrary HTML document."""
        url = path if path.startswith("http") else urljoin(BASE_URL, path)
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        return response.text

    def get_team_rankings(self, scope: str) -> list[TeamRankingEntry]:
        config = _scope_config(scope)
        context = self._ranking_context()
        payload = {
            "rankingId": UCI_RANKING_ID,
            "disciplineId": UCI_DISCIPLINE_ID,
            "rankingTypeId": UCI_RANKING_TYPE_ID,
            "page": 1,
            "pageSize": 500,
            "skip": 0,
            "take": 500,
            "filter[logic]": "and",
        }
        filters = [
            ("RaceTypeId", UCI_RACE_TYPE_ID),
            ("CategoryId", UCI_CATEGORY_ID),
            ("SeasonId", context["season_id"]),
            ("MomentId", context["moment_id"]),
            ("CountryId", ""),
            ("IndividualName", ""),
            ("TeamName", ""),
        ]
        for index, (field, value) in enumerate(filters):
            payload[f"filter[filters][{index}][field]"] = field
            payload[f"filter[filters][{index}][value]"] = value

        ranking_rows = self._post_json("ObjectRankings/", payload).get("data", [])
        ranking_by_name = {
            _normalize_team_name(str(row.get("TeamName") or "")): row
            for row in ranking_rows
            if row.get("TeamName")
        }

        entries: list[TeamRankingEntry] = []
        missing: list[str] = []
        for tracked in self._tracked_proteams():
            candidate_names = [tracked["team_name"]]
            candidate_names.extend(str(tracked.get("aliases") or "").split(";"))
            ranking = next(
                (
                    ranking_by_name.get(_normalize_team_name(candidate))
                    for candidate in candidate_names
                    if candidate and ranking_by_name.get(_normalize_team_name(candidate)) is not None
                ),
                None,
            )
            if ranking is None:
                missing.append(tracked["team_name"])
                continue

            object_id = int(ranking["ObjectId"])
            team_path = f"uci-team/{object_id}"
            entries.append(
                TeamRankingEntry(
                    team_rank=int(ranking["Rank"]),
                    team_name=tracked["team_name"],
                    team_slug=tracked.get("pcs_team_slug") or tracked["team_slug"],
                    team_class=tracked.get("team_class") or "PRT",
                    ranking_points=float(ranking.get("Points") or 0.0),
                    team_path=team_path,
                    breakdown_path=(
                        f"{UCI_BASE_URL}TeamRankingDetails/{object_id}"
                        f"?rankingId={UCI_RANKING_ID}&groupId={UCI_GROUP_ID}"
                        f"&momentId={context['moment_id']}&rankingTypeId={UCI_RANKING_TYPE_ID}"
                    ),
                )
            )

        if missing:
            raise RuntimeError(f"UCI ranking did not contain tracked ProTeams: {', '.join(missing)}")
        return sorted(entries, key=lambda entry: entry.team_rank)

    def get_team_breakdown(self, team_path: str, scope: str) -> TeamBreakdown:
        _scope_config(scope)
        context = self._ranking_context()
        try:
            object_id = int(team_path.rstrip("/").rsplit("/", 1)[-1])
        except ValueError as exc:
            raise ValueError(f"Unsupported UCI team path: {team_path}") from exc

        payload = {
            "objectId": object_id,
            "groupId": UCI_GROUP_ID,
            "momentId": context["moment_id"],
            "rankingTypeId": UCI_RANKING_TYPE_ID,
            "rankingId": UCI_RANKING_ID,
            "disciplineSeasonId": context["season_id"],
            "disciplineId": UCI_DISCIPLINE_ID,
            "categoryId": UCI_CATEGORY_ID,
            "raceTypeId": UCI_RACE_TYPE_ID,
            "page": 1,
            "pageSize": 200,
            "skip": 0,
            "take": 200,
        }
        rider_rows = self._post_json("RidersResults/", payload).get("data", [])
        rows: list[dict[str, Any]] = []
        for rank, rider in enumerate(rider_rows, start=1):
            rider_name = str(rider.get("IndividualFullName") or rider.get("DisplayName") or "").strip()
            if not rider_name:
                continue
            rows.append(
                {
                    "season_year": UCI_SEASON_YEAR,
                    "rider_name": rider_name,
                    "rider_slug": _slugify(rider_name),
                    "team_rank_within_counted_list": rank,
                    "points_counted": float(rider.get("Points") or 0.0),
                    "points_not_counted": 0.0,
                    "sanction_points": float(rider.get("SanctionPoints") or 0.0),
                }
            )

        source_url = (
            f"{UCI_BASE_URL}TeamRankingDetails/{object_id}"
            f"?rankingId={UCI_RANKING_ID}&groupId={UCI_GROUP_ID}"
            f"&momentId={context['moment_id']}&rankingTypeId={UCI_RANKING_TYPE_ID}"
        )
        return TeamBreakdown(
            rows=rows,
            total_counted_points=sum(row["points_counted"] for row in rows),
            sanction_points_total=sum(row["sanction_points"] for row in rows),
            source_url=source_url,
        )

    def _ranking_context(self) -> dict[str, int]:
        if self._context is not None:
            return self._context

        seasons = self._get_json("GetDisciplineSeasons/", {"disciplineId": UCI_DISCIPLINE_ID})
        season = next((row for row in seasons if int(row.get("Year") or 0) == UCI_SEASON_YEAR), None)
        if season is None:
            raise RuntimeError(f"UCI DataRide has no road season for {UCI_SEASON_YEAR}.")
        season_id = int(season["Id"])

        moments = self._get_json(
            "GetRankingMoments/",
            {
                "disciplineId": UCI_DISCIPLINE_ID,
                "disciplineSeasonId": season_id,
                "rankingId": UCI_RANKING_ID,
            },
        )
        moment = next((row for row in moments if int(row.get("Id") or 0) > 0), None)
        if moment is None:
            raise RuntimeError(f"UCI DataRide has no published team ranking for {UCI_SEASON_YEAR}.")

        self._context = {"season_id": season_id, "moment_id": int(moment["Id"])}
        return self._context

    def _tracked_proteams(self) -> list[dict[str, str]]:
        with self.manifest_path.open(newline="", encoding="utf-8") as handle:
            return [
                row
                for row in csv.DictReader(handle)
                if str(row.get("enabled") or "true").strip().lower() not in {"0", "false", "no", "n", "off"}
            ]

    def _get_json(self, path: str, params: dict[str, Any]) -> Any:
        response = self.session.get(urljoin(UCI_BASE_URL, path), params=params, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def _post_json(self, path: str, data: dict[str, Any]) -> dict[str, Any]:
        response = self.session.post(urljoin(UCI_BASE_URL, path), data=data, timeout=self.timeout)
        response.raise_for_status()
        return response.json()


def _normalize_team_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold()).replace("team", "")


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")

def _scope_config(scope: str) -> dict[str, str]:
    if scope not in SCOPE_CONFIG:
        raise ValueError(f"Unsupported PCS scope: {scope}")
    return SCOPE_CONFIG[scope]


def _parse_team_rankings(html: str, scope: str) -> list[TeamRankingEntry]:
    soup = BeautifulSoup(html, "html.parser")
    table = _find_table_with_headers(soup, {"#", "Team", "Class", "Points"})
    if table is None:
        raise ValueError("Could not find the PCS team rankings table.")

    config = _scope_config(scope)
    entries: list[TeamRankingEntry] = []

    for row in table.find_all("tr")[1:]:
        cells = row.find_all("td")
        if len(cells) < 6:
            continue

        team_rank = _parse_int(cells[0].get_text(" ", strip=True))
        team_name = cells[3].get_text(" ", strip=True)
        team_class = cells[4].get_text(" ", strip=True)
        ranking_points = _parse_number(cells[5].get_text(" ", strip=True))
        links = [link.get("href", "").strip("/") for link in row.find_all("a", href=True)]
        team_path = next((link for link in links if link.startswith("team/") and "/results/" not in link), "")

        if team_rank is None or not team_name or not team_class or not team_path:
            continue

        team_slug = team_path.split("/", 1)[1]
        entries.append(
            TeamRankingEntry(
                team_rank=team_rank,
                team_name=team_name,
                team_slug=team_slug,
                team_class=team_class,
                ranking_points=ranking_points,
                team_path=team_path,
                breakdown_path=f"{team_path}/{config['breakdown_suffix']}",
            )
        )

    return entries


def _parse_current_breakdown(html: str, source_url: str) -> TeamBreakdown:
    soup = BeautifulSoup(html, "html.parser")
    table = _find_table_with_headers(
        soup, {"#", "rider", "Points counted", "Points not counted", "Sanctions"}
    )
    if table is None:
        raise ValueError("Could not find the PCS current UCI world teams breakdown table.")

    total_counted_points = 0.0
    rows: list[dict[str, Any]] = []

    for row in table.find_all("tr")[1:]:
        cells = row.find_all("td")
        if len(cells) < 5:
            continue

        rank_text = cells[0].get_text(" ", strip=True)
        rider_name = cells[1].get_text(" ", strip=True)
        if rank_text == "" and rider_name == "":
            total_counted_points = _parse_number(cells[2].get_text(" ", strip=True))
            continue

        rider_rank = _parse_int(rank_text)
        if rider_rank is None or not rider_name:
            continue

        rider_link = row.find("a", href=True)
        rider_slug = _extract_slug(rider_link.get("href", ""), prefix="rider")
        rows.append(
            {
                "season_year": _extract_year_from_team_heading(soup),
                "rider_name": rider_name,
                "rider_slug": rider_slug,
                "team_rank_within_counted_list": rider_rank,
                "points_counted": _parse_number(cells[2].get_text(" ", strip=True)),
                "points_not_counted": _parse_number(cells[3].get_text(" ", strip=True)),
                "sanction_points": _parse_number(cells[4].get_text(" ", strip=True)),
            }
        )

    return TeamBreakdown(
        rows=rows,
        total_counted_points=total_counted_points or sum(row["points_counted"] for row in rows),
        sanction_points_total=sum(row["sanction_points"] for row in rows),
        source_url=source_url,
    )


def _parse_cycle_breakdown(html: str, source_url: str) -> TeamBreakdown:
    soup = BeautifulSoup(html, "html.parser")
    rider_table = _find_table_with_headers(
        soup,
        {"Season", "Rider", "Nth best rider for team", "Points counted", "Not counted", "Sanction points"},
    )
    if rider_table is None:
        raise ValueError("Could not find the PCS cycle ranking breakdown table.")

    total_counted_points = 0.0
    sanction_points_total = 0.0
    rows: list[dict[str, Any]] = []

    for row in rider_table.find_all("tr")[1:]:
        cells = row.find_all("td")
        if len(cells) < 6:
            continue

        season_text = cells[0].get_text(" ", strip=True)
        rider_name = cells[1].get_text(" ", strip=True)
        if season_text == "" and rider_name == "":
            total_counted_points = _parse_number(cells[3].get_text(" ", strip=True))
            sanction_points_total = _parse_number(cells[5].get_text(" ", strip=True))
            continue

        season_year = _parse_int(season_text)
        rider_rank = _parse_int(cells[2].get_text(" ", strip=True))
        if season_year is None or rider_rank is None or not rider_name:
            continue

        rider_link = row.find("a", href=True)
        rider_slug = _extract_slug(rider_link.get("href", ""), prefix="rider")
        rows.append(
            {
                "season_year": season_year,
                "rider_name": rider_name,
                "rider_slug": rider_slug,
                "team_rank_within_counted_list": rider_rank,
                "points_counted": _parse_number(cells[3].get_text(" ", strip=True)),
                "points_not_counted": _parse_number(cells[4].get_text(" ", strip=True)),
                "sanction_points": _parse_number(cells[5].get_text(" ", strip=True)),
            }
        )

    if sanction_points_total == 0.0:
        sanction_points_total = sum(row["sanction_points"] for row in rows)

    return TeamBreakdown(
        rows=rows,
        total_counted_points=total_counted_points or sum(row["points_counted"] for row in rows),
        sanction_points_total=sanction_points_total,
        source_url=source_url,
    )


def _find_table_with_headers(soup: BeautifulSoup, required_headers: set[str]) -> BeautifulSoup | None:
    normalized_required = {header.casefold() for header in required_headers}
    for table in soup.find_all("table"):
        headers = {th.get_text(" ", strip=True).casefold() for th in table.find_all("th")}
        if normalized_required.issubset(headers):
            return table
    return None


def _parse_number(text: str) -> float:
    cleaned = text.replace(",", "").strip()
    if cleaned in {"", "-"}:
        return 0.0
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _parse_int(text: str) -> int | None:
    cleaned = text.strip()
    return int(cleaned) if cleaned.isdigit() else None


def _extract_slug(href: str, prefix: str) -> str:
    if not href:
        return ""
    normalized = href.strip("/")
    parts = normalized.split("/")
    if len(parts) < 2 or parts[0] != prefix:
        return ""
    return parts[1]


def _extract_year_from_team_heading(soup: BeautifulSoup) -> int | None:
    heading = soup.find("h2")
    if heading is None:
        return None
    text = heading.get_text(" ", strip=True)
    if len(text) >= 4 and text[:4].isdigit():
        return int(text[:4])
    return None
