from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import json
import math
import os
import re
import time
from typing import Any, Iterable
from urllib.parse import urlencode

import pandas as pd
import requests


FIRECRAWL_SCRAPE_URL = "https://api.firecrawl.dev/v2/scrape"
FIRECRAWL_SEARCH_URL = "https://api.firecrawl.dev/v2/search"
OPEN_METEO_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

PARCOURS_CLASSES = {
    "flat",
    "rolling",
    "hilly",
    "mountain",
    "high_mountain",
    "itt",
    "ttt",
    "mixed",
    "unknown",
}

STAGE_ENVIRONMENT_COLUMNS = [
    "race_id",
    "race_name",
    "year",
    "category",
    "race_type",
    "stage_id",
    "stage_name",
    "race_date",
    "start_location",
    "finish_location",
    "distance_km",
    "elevation_gain_m",
    "elevation_gain_per_km",
    "max_altitude_m",
    "uphill_distance_km",
    "vertical_m_last_10km",
    "vertical_m_at_finish",
    "hc_climbs",
    "cat1_climbs",
    "cat2_climbs",
    "cat3_climbs",
    "cat4_climbs",
    "summit_finish",
    "is_itt",
    "is_ttt",
    "source_profile_class",
    "source_profile_score",
    "parcours_class",
    "parcours_difficulty_score",
    "parcours_confidence",
    "profile_image_url",
    "parcours_source_url",
    "parcours_source",
    "parcours_evidence",
    "start_latitude",
    "start_longitude",
    "finish_latitude",
    "finish_longitude",
    "weather_temperature_mean_c",
    "weather_temperature_min_c",
    "weather_temperature_max_c",
    "weather_precipitation_mm",
    "weather_wind_speed_mean_kph",
    "weather_wind_gust_max_kph",
    "weather_wind_direction_deg",
    "weather_relative_humidity_mean_pct",
    "weather_confidence",
    "weather_source",
    "extracted_at_utc",
]

RACE_ENVIRONMENT_COLUMNS = [
    "race_id",
    "race_name",
    "year",
    "category",
    "race_type",
    "stage_count_enriched",
    "distance_km",
    "elevation_gain_m",
    "elevation_gain_per_km",
    "max_altitude_m",
    "flat_stage_share",
    "rolling_stage_share",
    "hilly_stage_share",
    "mountain_stage_share",
    "high_mountain_stage_share",
    "itt_km",
    "ttt_km",
    "summit_finish_count",
    "parcours_class",
    "parcours_difficulty_score",
    "parcours_confidence",
    "weather_temperature_mean_c",
    "weather_precipitation_mm",
    "weather_wind_speed_mean_kph",
    "weather_wind_gust_max_kph",
    "weather_confidence",
    "parcours_source",
    "weather_source",
    "extracted_at_utc",
]


RACE_ENVIRONMENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "stage_name": {"type": ["string", "null"]},
        "race_date": {
            "type": ["string", "null"],
            "description": "Race or stage date in YYYY-MM-DD format.",
        },
        "start_location": {"type": ["string", "null"]},
        "finish_location": {"type": ["string", "null"]},
        "distance_km": {"type": ["number", "null"]},
        "elevation_gain_m": {"type": ["number", "null"]},
        "max_altitude_m": {"type": ["number", "null"]},
        "uphill_distance_km": {"type": ["number", "null"]},
        "vertical_m_last_10km": {"type": ["number", "null"]},
        "vertical_m_at_finish": {"type": ["number", "null"]},
        "hc_climbs": {"type": ["integer", "null"]},
        "cat1_climbs": {"type": ["integer", "null"]},
        "cat2_climbs": {"type": ["integer", "null"]},
        "cat3_climbs": {"type": ["integer", "null"]},
        "cat4_climbs": {"type": ["integer", "null"]},
        "summit_finish": {"type": ["boolean", "null"]},
        "is_itt": {"type": ["boolean", "null"]},
        "is_ttt": {"type": ["boolean", "null"]},
        "source_profile_class": {
            "type": ["string", "null"],
            "enum": [
                "flat",
                "rolling",
                "hilly",
                "mountain",
                "high_mountain",
                "itt",
                "ttt",
                "mixed",
                "unknown",
                None,
            ],
        },
        "source_profile_score": {
            "type": ["number", "null"],
            "description": "A profile score explicitly printed by the source, if present.",
        },
        "profile_image_url": {"type": ["string", "null"]},
        "evidence": {"type": ["string", "null"]},
        "extraction_confidence": {
            "type": ["string", "null"],
            "enum": ["high", "medium", "low", "missing", None],
        },
    },
    "required": [],
}

RACE_ENVIRONMENT_PROMPT = """
Extract course and route-profile facts for this cycling race or stage. Use only facts
that are visible on the page or its embedded race-profile image. Never invent a
numeric elevation value from the shape of a graphic. Numeric elevation fields must
be explicitly printed by the source. A visual profile may support only the broad
source_profile_class and must receive low confidence unless the page explicitly
labels the profile. Normalize route types to flat, rolling, hilly, mountain,
high_mountain, itt, ttt, mixed, or unknown. Use null for every unavailable field.
The evidence field must briefly identify the exact visible facts used.
""".strip()


def _to_float(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _to_int(value: object) -> int | None:
    number = _to_float(value)
    return int(number) if number is not None else None


def _to_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    normalized = str(value).strip().casefold()
    if normalized in {"true", "yes", "1"}:
        return True
    if normalized in {"false", "no", "0"}:
        return False
    return None


def normalize_profile_class(value: object) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().casefold()).strip("_")
    aliases = {
        "high_mountains": "high_mountain",
        "high_mountain_stage": "high_mountain",
        "mountains": "mountain",
        "mountainous": "mountain",
        "hill": "hilly",
        "hills": "hilly",
        "undulating": "rolling",
        "time_trial": "itt",
        "individual_time_trial": "itt",
        "team_time_trial": "ttt",
    }
    normalized = aliases.get(normalized, normalized)
    return normalized if normalized in PARCOURS_CLASSES else "unknown"


def calculate_parcours_features(record: dict[str, Any]) -> dict[str, Any]:
    enriched = dict(record)
    distance_km = _to_float(record.get("distance_km"))
    elevation_gain_m = _to_float(record.get("elevation_gain_m"))
    max_altitude_m = _to_float(record.get("max_altitude_m"))
    gain_density = (
        elevation_gain_m / distance_km
        if elevation_gain_m is not None and distance_km is not None and distance_km > 0
        else None
    )

    climb_counts = {
        "hc": max(0, _to_int(record.get("hc_climbs")) or 0),
        "cat1": max(0, _to_int(record.get("cat1_climbs")) or 0),
        "cat2": max(0, _to_int(record.get("cat2_climbs")) or 0),
        "cat3": max(0, _to_int(record.get("cat3_climbs")) or 0),
        "cat4": max(0, _to_int(record.get("cat4_climbs")) or 0),
    }
    climb_load = (
        10.0 * climb_counts["hc"]
        + 6.0 * climb_counts["cat1"]
        + 3.0 * climb_counts["cat2"]
        + 1.5 * climb_counts["cat3"]
        + 0.5 * climb_counts["cat4"]
    )
    summit_finish = bool(_to_bool(record.get("summit_finish")))
    is_itt = bool(_to_bool(record.get("is_itt")))
    is_ttt = bool(_to_bool(record.get("is_ttt")))
    source_class = normalize_profile_class(record.get("source_profile_class"))

    if is_ttt or source_class == "ttt":
        parcours_class = "ttt"
    elif is_itt or source_class == "itt":
        parcours_class = "itt"
    elif gain_density is not None:
        major_climbs = climb_counts["hc"] + climb_counts["cat1"]
        if gain_density >= 30 and (
            (max_altitude_m or 0) >= 1_800
            or major_climbs >= 2
            or (summit_finish and (elevation_gain_m or 0) >= 3_500)
        ):
            parcours_class = "high_mountain"
        elif gain_density >= 25 or major_climbs >= 2:
            parcours_class = "mountain"
        elif gain_density >= 15 or climb_load >= 8:
            parcours_class = "hilly"
        elif gain_density >= 5:
            parcours_class = "rolling"
        else:
            parcours_class = "flat"
    elif source_class != "unknown":
        parcours_class = source_class
    else:
        parcours_class = "unknown"

    density_score = min(60.0, max(0.0, (gain_density or 0.0) * 2.0))
    climb_score = min(20.0, climb_load)
    summit_score = 10.0 if summit_finish else 0.0
    altitude_score = min(10.0, max(0.0, ((max_altitude_m or 0.0) - 1_000.0) / 150.0))
    difficulty_score = (round(min(100.0, density_score + climb_score + summit_score + altitude_score), 2)
                        if gain_density is not None else None)

    if gain_density is not None:
        confidence = "high" if distance_km is not None and elevation_gain_m is not None else "medium"
    elif source_class != "unknown":
        raw_confidence = str(record.get("extraction_confidence") or "low").casefold()
        confidence = raw_confidence if raw_confidence in {"high", "medium", "low"} else "low"
    else:
        confidence = "missing"

    enriched.update(
        {
            "distance_km": distance_km,
            "elevation_gain_m": elevation_gain_m,
            "elevation_gain_per_km": round(gain_density, 3) if gain_density is not None else None,
            "max_altitude_m": max_altitude_m,
            "hc_climbs": climb_counts["hc"],
            "cat1_climbs": climb_counts["cat1"],
            "cat2_climbs": climb_counts["cat2"],
            "cat3_climbs": climb_counts["cat3"],
            "cat4_climbs": climb_counts["cat4"],
            "summit_finish": summit_finish,
            "is_itt": is_itt,
            "is_ttt": is_ttt,
            "source_profile_class": source_class,
            "parcours_class": parcours_class,
            "parcours_difficulty_score": difficulty_score,
            "parcours_confidence": confidence,
        }
    )
    return enriched


@dataclass(slots=True)
class FirecrawlRaceEnvironmentClient:
    api_key: str | None = None
    timeout: int = 180
    delay_seconds: float = 2.0
    max_attempts: int = 3
    _last_request_at: float = field(init=False, default=0.0, repr=False)

    def __post_init__(self) -> None:
        self.api_key = self.api_key or os.getenv("FIRECRAWL_API_KEY")
        if not self.api_key:
            raise ValueError("FIRECRAWL_API_KEY is required for race-environment extraction")
        self._last_request_at = 0.0

    def extract(self, url: str) -> dict[str, Any]:
        payload = {
            "url": url,
            "formats": [
                {
                    "type": "json",
                    "schema": RACE_ENVIRONMENT_SCHEMA,
                    "prompt": RACE_ENVIRONMENT_PROMPT,
                }
            ],
            "onlyMainContent": False,
            "proxy": "enhanced",
        }
        retryable = {429, 500, 502, 503, 504}
        last_error: Exception | None = None
        for attempt in range(max(1, self.max_attempts)):
            self._wait_for_slot()
            response = requests.post(
                FIRECRAWL_SCRAPE_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout,
            )
            if response.status_code in retryable and attempt + 1 < self.max_attempts:
                time.sleep(2**attempt)
                continue
            try:
                response.raise_for_status()
                body = response.json()
                data = body.get("data", body)
                result = data.get("json") if isinstance(data, dict) else None
                if isinstance(result, str):
                    result = json.loads(result)
                if not isinstance(result, dict):
                    raise ValueError(f"Firecrawl returned no structured JSON for {url}")
                return result
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt + 1 < self.max_attempts:
                    time.sleep(2**attempt)
        if last_error is not None:
            raise last_error
        raise ValueError(f"Firecrawl failed to extract {url}")

    def search_urls(self, query: str, limit: int = 5) -> list[str]:
        payload = {
            "query": query,
            "limit": max(1, min(int(limit), 10)),
            "sources": [{"type": "web"}],
        }
        retryable = {429, 500, 502, 503, 504}
        last_error: Exception | None = None
        for attempt in range(max(1, self.max_attempts)):
            self._wait_for_slot()
            response = requests.post(
                FIRECRAWL_SEARCH_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout,
            )
            if response.status_code in retryable and attempt + 1 < self.max_attempts:
                time.sleep(2**attempt)
                continue
            try:
                response.raise_for_status()
                body = response.json()
                data = body.get("data", body)
                if isinstance(data, dict):
                    items = data.get("web") or data.get("data") or []
                elif isinstance(data, list):
                    items = data
                else:
                    items = []
                urls: list[str] = []
                for item in items:
                    url = item.get("url") if isinstance(item, dict) else None
                    if url and str(url) not in urls:
                        urls.append(str(url))
                return urls
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt + 1 < self.max_attempts:
                    time.sleep(2**attempt)
        if last_error is not None:
            raise last_error
        return []

    def discover_procyclingstats_url(
        self,
        race_name: str,
        year: int,
        stage_id: str | None = None,
    ) -> str | None:
        stage_query = f' "stage {stage_id}"' if stage_id and stage_id != "race" else ""
        query = f'site:procyclingstats.com/race "{race_name}" {int(year)}{stage_query}'
        candidates = self.search_urls(query, limit=5)
        scored: list[tuple[int, str]] = []
        normalized_name_tokens = {
            token for token in re.findall(r"[a-z0-9]+", race_name.casefold()) if len(token) >= 3
        }
        for url in candidates:
            normalized_url = url.casefold()
            from urllib.parse import urlparse
            parsed = urlparse(url)
            parts = parsed.path.strip('/').split('/')
            expected_slug = re.sub(r'[^a-z0-9]+', '-', race_name.casefold()).strip('-')
            expected_stage = f'stage-{int(stage_id)}' if stage_id and str(stage_id).isdigit() else 'result'
            if (parsed.hostname not in {'www.procyclingstats.com', 'procyclingstats.com'}
                    or len(parts) < 4 or parts[0] != 'race'
                    or parts[1] != expected_slug or parts[2] != str(year)
                    or parts[3] != expected_stage):
                continue
            if "procyclingstats.com/race/" not in normalized_url:
                continue
            score = 0
            if f"/{int(year)}/" in normalized_url or f"-{int(year)}" in normalized_url:
                score += 4
            score += sum(token in normalized_url for token in normalized_name_tokens)
            if stage_id and stage_id != "race" and f"stage-{stage_id}" in normalized_url:
                score += 2
            scored.append((score, url))
        return max(scored, default=(0, None), key=lambda item: item[0])[1]

    def _wait_for_slot(self) -> None:
        wait_seconds = self.delay_seconds - (time.monotonic() - self._last_request_at)
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        self._last_request_at = time.monotonic()


@dataclass(slots=True)
class OpenMeteoClient:
    timeout: int = 45

    def geocode(self, location: str | None, country: str | None = None) -> dict[str, Any] | None:
        if not location or not str(location).strip():
            return None
        query = str(location).strip()
        if country and str(country).strip() and str(country).casefold() not in query.casefold():
            query = f"{query}, {str(country).strip()}"
        response = requests.get(
            OPEN_METEO_GEOCODING_URL,
            params={"name": query, "count": 5, "language": "en", "format": "json"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        results = response.json().get("results") or []
        if not results and "," in query:
            response = requests.get(
                OPEN_METEO_GEOCODING_URL,
                params={"name": query.split(",", 1)[0], "count": 5, "language": "en", "format": "json"},
                timeout=self.timeout,
            )
            response.raise_for_status()
            results = response.json().get("results") or []
        if not results:
            return None
        # Ambiguous locations require manual resolution, never a first-result guess.
        if country and str(country).strip().casefold() != 'nan':
            results = [r for r in results if str(r.get('country', '')).casefold() == str(country).strip().casefold()]
        if len(results) != 1:
            return None
        result = results[0]
        return {
            "name": result.get("name"),
            "country": result.get("country"),
            "latitude": _to_float(result.get("latitude")),
            "longitude": _to_float(result.get("longitude")),
        }

    def historical_daily(self, latitude: float, longitude: float, race_date: str) -> dict[str, Any] | None:
        parsed_date = pd.to_datetime(race_date, errors="coerce")
        if pd.isna(parsed_date):
            return None
        iso_date = parsed_date.date().isoformat()
        daily_fields = [
            "temperature_2m_mean",
            "temperature_2m_min",
            "temperature_2m_max",
            "precipitation_sum",
            "wind_speed_10m_mean",
            "wind_gusts_10m_max",
            "wind_direction_10m_dominant",
            "relative_humidity_2m_mean",
        ]
        response = requests.get(
            OPEN_METEO_ARCHIVE_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "start_date": iso_date,
                "end_date": iso_date,
                "daily": ",".join(daily_fields),
                "timezone": "UTC",
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        daily = response.json().get("daily") or {}
        if not daily.get("time"):
            return None
        return {
            "temperature_mean_c": _first_number(daily.get("temperature_2m_mean")),
            "temperature_min_c": _first_number(daily.get("temperature_2m_min")),
            "temperature_max_c": _first_number(daily.get("temperature_2m_max")),
            "precipitation_mm": _first_number(daily.get("precipitation_sum")),
            "wind_speed_mean_kph": _first_number(daily.get("wind_speed_10m_mean")),
            "wind_gust_max_kph": _first_number(daily.get("wind_gusts_10m_max")),
            "wind_direction_deg": _first_number(daily.get("wind_direction_10m_dominant")),
            "relative_humidity_mean_pct": _first_number(daily.get("relative_humidity_2m_mean")),
        }


def _first_number(values: object) -> float | None:
    if not isinstance(values, list) or not values:
        return None
    return _to_float(values[0])


def build_firstcycling_url(race_id: int, year: int, stage_id: str | None = None) -> str:
    params: dict[str, object] = {"r": int(race_id), "y": int(year)}
    if stage_id is not None and str(stage_id).strip():
        params["e"] = str(stage_id).strip()
    return f"https://firstcycling.com/race.php?{urlencode(params)}"


def parse_race_date(value: object, *, year: int, month: int | None = None) -> str | None:
    if value is not None and str(value).strip():
        parsed = pd.to_datetime(str(value), errors="coerce", dayfirst=False)
        if not pd.isna(parsed):
            return parsed.date().isoformat()
    if month is None:
        return None
    match = re.search(r"(?P<day>\d{1,2})\.(?P<month>\d{1,2})", str(value or ""))
    if not match:
        return None
    try:
        return date(year, int(match.group("month")), int(match.group("day"))).isoformat()
    except ValueError:
        return None


def date_label_to_iso(date_label: object, year: int) -> str | None:
    match = re.search(r"(?P<day>\d{1,2})\.(?P<month>\d{1,2})", str(date_label or ""))
    if not match:
        return None
    try:
        return date(year, int(match.group("month")), int(match.group("day"))).isoformat()
    except ValueError:
        return None


def enrich_weather(
    record: dict[str, Any],
    weather_client: OpenMeteoClient,
    *,
    country: str | None = None,
) -> dict[str, Any]:
    enriched = dict(record)
    race_date = str(record.get("race_date") or "").strip()
    geocoded: list[tuple[str, dict[str, Any]]] = []
    for prefix, field in (("start", "start_location"), ("finish", "finish_location")):
        location = record.get(field)
        result = weather_client.geocode(str(location), country) if location else None
        if result and result.get("latitude") is not None and result.get("longitude") is not None:
            enriched[f"{prefix}_latitude"] = result["latitude"]
            enriched[f"{prefix}_longitude"] = result["longitude"]
            geocoded.append((prefix, result))
        else:
            enriched[f"{prefix}_latitude"] = None
            enriched[f"{prefix}_longitude"] = None

    samples: list[dict[str, Any]] = []
    if race_date:
        seen_coordinates: set[tuple[float, float]] = set()
        for _, location in geocoded:
            coordinates = (float(location["latitude"]), float(location["longitude"]))
            rounded = (round(coordinates[0], 4), round(coordinates[1], 4))
            if rounded in seen_coordinates:
                continue
            seen_coordinates.add(rounded)
            weather = weather_client.historical_daily(*coordinates, race_date)
            if weather:
                samples.append(weather)

    mappings = {
        "temperature_mean_c": "weather_temperature_mean_c",
        "temperature_min_c": "weather_temperature_min_c",
        "temperature_max_c": "weather_temperature_max_c",
        "precipitation_mm": "weather_precipitation_mm",
        "wind_speed_mean_kph": "weather_wind_speed_mean_kph",
        "wind_gust_max_kph": "weather_wind_gust_max_kph",
        "wind_direction_deg": "weather_wind_direction_deg",
        "relative_humidity_mean_pct": "weather_relative_humidity_mean_pct",
    }
    for source_field, target_field in mappings.items():
        values = [sample[source_field] for sample in samples if sample.get(source_field) is not None]
        enriched[target_field] = round(sum(values) / len(values), 3) if values else None

    if len(samples) >= 2:
        enriched["weather_confidence"] = "high"
    elif len(samples) == 1:
        enriched["weather_confidence"] = "medium"
    else:
        enriched["weather_confidence"] = "missing"
    enriched["weather_source"] = "Open-Meteo Historical Weather API" if samples else None
    return enriched


def normalize_extraction(
    raw: dict[str, Any],
    *,
    race: dict[str, Any],
    stage_id: str,
    source_url: str,
) -> dict[str, Any]:
    record = {
        "race_id": int(race["race_id"]),
        "race_name": str(race["race_name"]),
        "year": int(race["year"]),
        "category": str(race.get("category") or ""),
        "race_type": str(race.get("race_type") or ""),
        "stage_id": stage_id,
        "stage_name": raw.get("stage_name") or ("Race" if stage_id == "race" else f"Stage {stage_id}"),
        "race_date": parse_race_date(raw.get("race_date"), year=int(race["year"])),
        "start_location": raw.get("start_location"),
        "finish_location": raw.get("finish_location"),
        "distance_km": _to_float(raw.get("distance_km")),
        "elevation_gain_m": _to_float(raw.get("elevation_gain_m")),
        "max_altitude_m": _to_float(raw.get("max_altitude_m")),
        "uphill_distance_km": _to_float(raw.get("uphill_distance_km")),
        "vertical_m_last_10km": _to_float(raw.get("vertical_m_last_10km")),
        "vertical_m_at_finish": _to_float(raw.get("vertical_m_at_finish")),
        "hc_climbs": _to_int(raw.get("hc_climbs")),
        "cat1_climbs": _to_int(raw.get("cat1_climbs")),
        "cat2_climbs": _to_int(raw.get("cat2_climbs")),
        "cat3_climbs": _to_int(raw.get("cat3_climbs")),
        "cat4_climbs": _to_int(raw.get("cat4_climbs")),
        "summit_finish": _to_bool(raw.get("summit_finish")),
        "is_itt": _to_bool(raw.get("is_itt")),
        "is_ttt": _to_bool(raw.get("is_ttt")),
        "source_profile_class": normalize_profile_class(raw.get("source_profile_class")),
        "source_profile_score": _to_float(raw.get("source_profile_score")),
        "profile_image_url": raw.get("profile_image_url"),
        "parcours_source_url": source_url,
        "parcours_source": raw.get("_source_name") or "FirstCycling via Firecrawl JSON extraction",
        "parcours_evidence": raw.get("evidence"),
        "extraction_confidence": raw.get("extraction_confidence"),
        "extracted_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return calculate_parcours_features(record)


def merge_course_extractions(
    primary: dict[str, Any],
    fallback: dict[str, Any],
    *,
    fallback_url: str,
) -> dict[str, Any]:
    merged = dict(primary)
    unknown_values = {None, "", "unknown", "missing"}
    for field_name in RACE_ENVIRONMENT_SCHEMA["properties"]:
        primary_value = merged.get(field_name)
        fallback_value = fallback.get(field_name)
        if primary_value in unknown_values and fallback_value not in unknown_values:
            merged[field_name] = fallback_value

    evidence = [
        str(value).strip()
        for value in (primary.get("evidence"), fallback.get("evidence"))
        if value is not None and str(value).strip()
    ]
    merged["evidence"] = " | ".join(dict.fromkeys(evidence)) or None
    merged["_source_name"] = "FirstCycling and ProCyclingStats via Firecrawl JSON extraction"
    merged["_fallback_url"] = fallback_url
    return merged


def aggregate_race_environment(stage_df: pd.DataFrame) -> pd.DataFrame:
    if stage_df.empty:
        return pd.DataFrame(columns=RACE_ENVIRONMENT_COLUMNS)

    rows: list[dict[str, Any]] = []
    for _, group in stage_df.groupby(["race_id", "year"], dropna=False, sort=True):
        first = group.iloc[0]
        classes = group["parcours_class"].fillna("unknown").astype(str)
        non_tt = classes[~classes.isin(["itt", "ttt", "unknown"])]
        total_distance = pd.to_numeric(group["distance_km"], errors="coerce").sum(min_count=len(group))
        total_gain = pd.to_numeric(group["elevation_gain_m"], errors="coerce").sum(min_count=len(group))
        gain_density = (
            float(total_gain) / float(total_distance)
            if pd.notna(total_gain) and pd.notna(total_distance) and float(total_distance) > 0
            else None
        )
        if len(group) == 1:
            overall_class = str(first.get("parcours_class") or "unknown")
        elif classes.eq('unknown').any():
            overall_class = 'unknown'
        elif non_tt.empty:
            overall_class = "mixed" if classes.nunique() > 1 else str(classes.iloc[0])
        elif non_tt.nunique() == 1 and not classes.isin(["itt", "ttt"]).any():
            overall_class = str(non_tt.iloc[0])
        else:
            overall_class = "mixed"

        confidences = group["parcours_confidence"].fillna("missing").astype(str)
        confidence_rank = {"missing": 0, "low": 1, "medium": 2, "high": 3}
        minimum_confidence = min(confidences, key=lambda value: confidence_rank.get(value, 0))
        weather_confidences = group["weather_confidence"].fillna("missing").astype(str)
        minimum_weather_confidence = min(
            weather_confidences, key=lambda value: confidence_rank.get(value, 0)
        )

        def mean_column(column: str) -> float | None:
            values = pd.to_numeric(group[column], errors="coerce")
            return round(float(values.mean()), 3) if values.notna().any() else None

        denominator = max(1, len(classes[~classes.isin(['itt', 'ttt'])]))
        rows.append(
            {
                "race_id": int(first["race_id"]),
                "race_name": first["race_name"],
                "year": int(first["year"]),
                "category": first["category"],
                "race_type": first["race_type"],
                "stage_count_enriched": int(len(group)),
                "distance_km": round(float(total_distance), 3) if pd.notna(total_distance) else None,
                "elevation_gain_m": round(float(total_gain), 3) if pd.notna(total_gain) else None,
                "elevation_gain_per_km": round(gain_density, 3) if gain_density is not None else None,
                "max_altitude_m": pd.to_numeric(group["max_altitude_m"], errors="coerce").max(),
                "flat_stage_share": round(float((non_tt == "flat").sum()) / denominator, 4),
                "rolling_stage_share": round(float((non_tt == "rolling").sum()) / denominator, 4),
                "hilly_stage_share": round(float((non_tt == "hilly").sum()) / denominator, 4),
                "mountain_stage_share": round(float((non_tt == "mountain").sum()) / denominator, 4),
                "high_mountain_stage_share": round(
                    float((non_tt == "high_mountain").sum()) / denominator, 4
                ),
                "itt_km": pd.to_numeric(
                    group.loc[classes == "itt", "distance_km"], errors="coerce"
                ).sum(min_count=1),
                "ttt_km": pd.to_numeric(
                    group.loc[classes == "ttt", "distance_km"], errors="coerce"
                ).sum(min_count=1),
                "summit_finish_count": int(group["summit_finish"].fillna(False).astype(bool).sum()),
                "parcours_class": overall_class,
                "parcours_difficulty_score": mean_column("parcours_difficulty_score"),
                "parcours_confidence": minimum_confidence,
                "weather_temperature_mean_c": mean_column("weather_temperature_mean_c"),
                "weather_precipitation_mm": pd.to_numeric(
                    group["weather_precipitation_mm"], errors="coerce"
                ).sum(min_count=1),
                "weather_wind_speed_mean_kph": mean_column("weather_wind_speed_mean_kph"),
                "weather_wind_gust_max_kph": pd.to_numeric(
                    group["weather_wind_gust_max_kph"], errors="coerce"
                ).max(),
                "weather_confidence": minimum_weather_confidence,
                "parcours_source": _join_unique(group["parcours_source"]),
                "weather_source": _join_unique(group["weather_source"]),
                "extracted_at_utc": max(group["extracted_at_utc"].dropna().astype(str)),
            }
        )
    return pd.DataFrame(rows, columns=RACE_ENVIRONMENT_COLUMNS)


def _join_unique(values: Iterable[object]) -> str | None:
    unique = sorted({str(value).strip() for value in values if value is not None and str(value).strip()})
    return "; ".join(unique) if unique else None


def validate_stage_environment(frame: pd.DataFrame) -> dict[str, Any]:
    missing_columns = [column for column in STAGE_ENVIRONMENT_COLUMNS if column not in frame.columns]
    duplicate_count = int(frame.duplicated(["race_id", "year", "stage_id"]).sum()) if not frame.empty else 0
    invalid_classes = sorted(
        set(frame.get("parcours_class", pd.Series(dtype=str)).dropna().astype(str)) - PARCOURS_CLASSES
    )
    invalid_scores = int(
        (pd.to_numeric(frame.get("parcours_difficulty_score"), errors="coerce").notna()
         & ~pd.to_numeric(frame.get("parcours_difficulty_score"), errors="coerce").between(0, 100)).sum()
    ) if not frame.empty else 0
    report = {
        "row_count": int(len(frame)),
        "race_edition_count": int(frame[["race_id", "year"]].drop_duplicates().shape[0]) if not frame.empty else 0,
        "missing_columns": missing_columns,
        "duplicate_key_count": duplicate_count,
        "invalid_parcours_classes": invalid_classes,
        "invalid_difficulty_score_count": invalid_scores,
        "parcours_known_count": int(frame.get("parcours_class", pd.Series(dtype=str)).ne("unknown").sum()),
        "weather_known_count": int(frame.get("weather_confidence", pd.Series(dtype=str)).ne("missing").sum()),
    }
    report["valid"] = not (
        frame.empty
        or report["missing_columns"]
        or report["duplicate_key_count"]
        or report["invalid_parcours_classes"]
        or report["invalid_difficulty_score_count"]
    )
    return report
