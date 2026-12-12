from __future__ import annotations

import pandas as pd
import pytest

from uci_points_model.race_environment import (
    aggregate_race_environment,
    calculate_parcours_features,
    date_label_to_iso,
    merge_course_extractions,
    validate_stage_environment,
)


def test_calculate_parcours_features_uses_elevation_density() -> None:
    cases = [
        ({"distance_km": 200, "elevation_gain_m": 800}, "flat"),
        ({"distance_km": 200, "elevation_gain_m": 2_000}, "rolling"),
        ({"distance_km": 200, "elevation_gain_m": 3_800}, "hilly"),
        ({"distance_km": 180, "elevation_gain_m": 4_800}, "mountain"),
        (
            {
                "distance_km": 160,
                "elevation_gain_m": 5_200,
                "max_altitude_m": 2_100,
            },
            "high_mountain",
        ),
    ]
    for raw, expected in cases:
        result = calculate_parcours_features(raw)
        assert result["parcours_class"] == expected
        assert 0 <= result["parcours_difficulty_score"] <= 100
        assert result["parcours_confidence"] == "high"


def test_time_trial_precedence_and_source_fallback() -> None:
    ttt = calculate_parcours_features(
        {"distance_km": 30, "elevation_gain_m": 900, "is_ttt": True}
    )
    assert ttt["parcours_class"] == "ttt"

    source_only = calculate_parcours_features(
        {"source_profile_class": "hilly", "extraction_confidence": "medium"}
    )
    assert source_only["parcours_class"] == "hilly"
    assert source_only["parcours_confidence"] == "medium"


def test_aggregate_stage_race_preserves_composition() -> None:
    rows = []
    for stage_id, route_class, distance, gain, itt in [
        ("1", "flat", 180, 600, False),
        ("2", "hilly", 170, 3_000, False),
        ("3", "mountain", 150, 4_200, False),
        ("4", "itt", 25, 200, True),
    ]:
        rows.append(
            {
                "race_id": 1,
                "race_name": "Example Tour",
                "year": 2026,
                "category": "2.Pro",
                "race_type": "Stage race",
                "stage_id": stage_id,
                "distance_km": distance,
                "elevation_gain_m": gain,
                "elevation_gain_per_km": gain / distance,
                "max_altitude_m": 1_800 if route_class == "mountain" else 400,
                "parcours_class": route_class,
                "parcours_difficulty_score": 50,
                "parcours_confidence": "high",
                "summit_finish": route_class == "mountain",
                "weather_temperature_mean_c": 20,
                "weather_precipitation_mm": 1,
                "weather_wind_speed_mean_kph": 12,
                "weather_wind_gust_max_kph": 25,
                "weather_confidence": "high",
                "parcours_source": "source",
                "weather_source": "weather",
                "extracted_at_utc": "2026-12-12T00:00:00+00:00",
            }
        )
    result = aggregate_race_environment(pd.DataFrame(rows)).iloc[0]
    assert result["parcours_class"] == "mixed"
    assert result["flat_stage_share"] == pytest.approx(1 / 3, abs=0.0001)
    assert result["hilly_stage_share"] == pytest.approx(1 / 3, abs=0.0001)
    assert result["mountain_stage_share"] == pytest.approx(1 / 3, abs=0.0001)
    assert result["itt_km"] == 25
    assert result["summit_finish_count"] == 1


def test_date_label_and_validation() -> None:
    assert date_label_to_iso("31.01", 2026) == "2026-01-31"
    assert date_label_to_iso("bad", 2026) is None

    frame = pd.DataFrame(columns=[])
    report = validate_stage_environment(frame)
    assert not report["valid"]
    assert report["missing_columns"]


def test_merge_course_extractions_fills_only_missing_values() -> None:
    primary = {
        "distance_km": 180.0,
        "elevation_gain_m": None,
        "source_profile_class": "unknown",
        "evidence": "FirstCycling lists 180 km.",
    }
    fallback = {
        "distance_km": 181.0,
        "elevation_gain_m": 3_200,
        "source_profile_class": "hilly",
        "evidence": "PCS lists 3,200 vertical metres.",
    }
    merged = merge_course_extractions(
        primary,
        fallback,
        fallback_url="https://www.procyclingstats.com/race/example/2026/result",
    )
    assert merged["distance_km"] == 180.0
    assert merged["elevation_gain_m"] == 3_200
    assert merged["source_profile_class"] == "hilly"
    assert "FirstCycling" in merged["evidence"]
    assert "PCS" in merged["evidence"]
