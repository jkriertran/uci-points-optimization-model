from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Mapping

import numpy as np
import pandas as pd

from uci_points_model.backtest import calibrate_weights
from uci_points_model.model import (
    COMPONENT_COLUMNS,
    DEFAULT_WEIGHTS,
    TARGET_HISTORY_KEY,
    add_score_component_percentiles,
    annotate_target_history,
    normalize_weights,
)


TARGET_COLUMN = "points_per_top10_form"
DEFAULT_TRAIN = Path("data/race_editions_training_2021_2025.csv")
DEFAULT_HOLDOUT = Path("data/race_editions_2026_holdout.csv")
DEFAULT_OUTPUT_DIR = Path("analysis/2026_holdout")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate the race-opportunity model on 2026.")
    parser.add_argument("--train", type=Path, default=DEFAULT_TRAIN)
    parser.add_argument("--holdout", type=Path, default=DEFAULT_HOLDOUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--search-iterations", type=int, default=2_000)
    parser.add_argument("--bootstrap-iterations", type=int, default=2_000)
    parser.add_argument("--seed", type=int, default=2026)
    return parser.parse_args()


def spearman(left: pd.Series, right: pd.Series) -> float:
    aligned = pd.concat([left, right], axis=1).dropna()
    if len(aligned) < 2:
        return 0.0
    left_rank = aligned.iloc[:, 0].rank(method="average")
    right_rank = aligned.iloc[:, 1].rank(method="average")
    if left_rank.nunique() < 2 or right_rank.nunique() < 2:
        return 0.0
    value = left_rank.corr(right_rank)
    return float(0.0 if pd.isna(value) else value)


def score_components(frame: pd.DataFrame, weights: Mapping[str, float]) -> pd.Series:
    normalized = normalize_weights(weights)
    score = pd.Series(0.0, index=frame.index, dtype=float)
    for name, column in COMPONENT_COLUMNS.items():
        score += frame[column] * normalized[name]
    return score


def build_prediction_frame(training: pd.DataFrame) -> pd.DataFrame:
    annotated = annotate_target_history(training)
    components = add_score_component_percentiles(annotated)
    prediction = (
        components.sort_values(["year", "month"])
        .groupby(TARGET_HISTORY_KEY, as_index=False)
        .agg(
            race_id=("race_id", "last"),
            race_name=("race_name", "last"),
            category=("category", "last"),
            race_type=("race_type", "last"),
            train_editions=("year", "count"),
            first_train_year=("year", "min"),
            last_train_year=("year", "max"),
            latest_startlist_size=("startlist_size", "last"),
            mean_startlist_size=("startlist_size", "mean"),
            historical_mean_efficiency=(TARGET_COLUMN, "mean"),
            previous_efficiency=(TARGET_COLUMN, "last"),
            historical_mean_total_points=("total_points", "mean"),
            top10_points_pct=("top10_points_pct", "mean"),
            winner_points_pct=("winner_points_pct", "mean"),
            field_softness_pct=("field_softness_pct", "mean"),
            depth_softness_pct=("depth_softness_pct", "mean"),
            finish_rate_pct=("finish_rate_pct", "mean"),
        )
    )
    return prediction


def prepare_holdout(holdout: pd.DataFrame) -> pd.DataFrame:
    prepared = holdout.copy()
    prepared[TARGET_HISTORY_KEY] = (
        prepared["race_id"].astype(str) + "::" + prepared["category"].astype(str)
    )
    return prepared


def add_benchmarks(
    evaluation: pd.DataFrame,
    training: pd.DataFrame,
    optimized_weights: Mapping[str, float],
) -> pd.DataFrame:
    result = evaluation.copy()
    result["optimized_score"] = score_components(result, optimized_weights)
    result["default_score"] = score_components(result, DEFAULT_WEIGHTS)
    result["points_only_score"] = result["top10_points_pct"]
    result["field_only_score"] = (
        result["field_softness_pct"] + result["depth_softness_pct"]
    ) / 2.0

    category_prior = training.groupby("category")[TARGET_COLUMN].mean()
    result["category_prior_score"] = result["category"].map(category_prior)
    return result


def metric_row(frame: pd.DataFrame, score_column: str, label: str) -> dict[str, float | int | str]:
    ranked = frame.dropna(subset=[score_column, "actual_efficiency"]).copy()
    n = len(ranked)
    top_k = max(3, math.ceil(n * 0.20)) if n else 0
    predicted_top = ranked.nlargest(top_k, score_column)
    actual_top = ranked.nlargest(top_k, "actual_efficiency")
    overlap = len(set(predicted_top[TARGET_HISTORY_KEY]) & set(actual_top[TARGET_HISTORY_KEY]))
    denominator = float(actual_top["actual_efficiency"].sum())
    overall_mean = float(ranked["actual_efficiency"].mean()) if n else 0.0
    selected_mean = float(predicted_top["actual_efficiency"].mean()) if top_k else 0.0
    predicted_rank = ranked[score_column].rank(ascending=False, method="average")
    actual_rank = ranked["actual_efficiency"].rank(ascending=False, method="average")
    return {
        "model": label,
        "score_column": score_column,
        "races": n,
        "top_k": top_k,
        "spearman": spearman(ranked[score_column], ranked["actual_efficiency"]),
        "top_k_precision": overlap / top_k if top_k else 0.0,
        "top_k_value_capture": (
            float(predicted_top["actual_efficiency"].sum()) / denominator if denominator else 0.0
        ),
        "top_k_mean_efficiency": selected_mean,
        "top_k_lift_vs_all": selected_mean / overall_mean if overall_mean else 0.0,
        "mean_absolute_rank_error": float((predicted_rank - actual_rank).abs().mean()),
    }


def bootstrap_intervals(
    frame: pd.DataFrame,
    score_column: str,
    iterations: int,
    seed: int,
) -> dict[str, list[float]]:
    rng = np.random.default_rng(seed)
    values = frame.dropna(subset=[score_column, "actual_efficiency"]).reset_index(drop=True)
    n = len(values)
    top_k = max(3, math.ceil(n * 0.20))
    correlations: list[float] = []
    lifts: list[float] = []
    for _ in range(iterations):
        sampled = values.iloc[rng.integers(0, n, n)].copy()
        correlations.append(spearman(sampled[score_column], sampled["actual_efficiency"]))
        selected = sampled.nlargest(top_k, score_column)["actual_efficiency"].mean()
        overall = sampled["actual_efficiency"].mean()
        lifts.append(float(selected / overall) if overall else 0.0)
    return {
        "spearman_95_ci": [float(v) for v in np.quantile(correlations, [0.025, 0.975])],
        "top_k_lift_95_ci": [float(v) for v in np.quantile(lifts, [0.025, 0.975])],
    }


def paired_bootstrap_difference(
    frame: pd.DataFrame,
    first_score: str,
    second_score: str,
    iterations: int,
    seed: int,
) -> dict[str, object]:
    rng = np.random.default_rng(seed)
    values = frame.dropna(
        subset=[first_score, second_score, "actual_efficiency"]
    ).reset_index(drop=True)
    differences: list[float] = []
    for _ in range(iterations):
        sampled = values.iloc[rng.integers(0, len(values), len(values))]
        first = spearman(sampled[first_score], sampled["actual_efficiency"])
        second = spearman(sampled[second_score], sampled["actual_efficiency"])
        differences.append(first - second)
    interval = np.quantile(differences, [0.025, 0.975])
    return {
        "metric": "spearman",
        "first_score": first_score,
        "second_score": second_score,
        "observed_difference": spearman(
            values[first_score], values["actual_efficiency"]
        )
        - spearman(values[second_score], values["actual_efficiency"]),
        "difference_95_ci": [float(interval[0]), float(interval[1])],
        "probability_first_exceeds_second": float(np.mean(np.array(differences) > 0)),
    }


def subgroup_metrics(frame: pd.DataFrame, score_column: str) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for dimension in ("race_type", "category"):
        for value, group in frame.groupby(dimension):
            if len(group) < 8:
                continue
            row = metric_row(group, score_column, "optimized")
            row.update({"dimension": dimension, "group": value})
            rows.append(row)
    return pd.DataFrame(rows)


def calibration_table(frame: pd.DataFrame, score_column: str) -> pd.DataFrame:
    calibrated = frame.copy()
    calibrated["predicted_quintile"] = pd.qcut(
        calibrated[score_column].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]
    )
    return (
        calibrated.groupby("predicted_quintile", observed=True)
        .agg(
            races=("actual_efficiency", "size"),
            mean_predicted_score=(score_column, "mean"),
            mean_actual_efficiency=("actual_efficiency", "mean"),
            median_actual_efficiency=("actual_efficiency", "median"),
        )
        .reset_index()
    )


def calls_table(frame: pd.DataFrame, score_column: str) -> pd.DataFrame:
    calls = frame.copy()
    calls["predicted_rank"] = calls[score_column].rank(ascending=False, method="min").astype(int)
    calls["actual_rank"] = calls["actual_efficiency"].rank(ascending=False, method="min").astype(int)
    calls["rank_error"] = calls["predicted_rank"] - calls["actual_rank"]
    columns = [
        "race_id",
        "race_name_2026",
        "category",
        "race_type",
        "train_editions",
        score_column,
        "actual_efficiency",
        "predicted_rank",
        "actual_rank",
        "rank_error",
    ]
    return calls[columns].sort_values("predicted_rank")


def markdown_table(frame: pd.DataFrame, float_digits: int = 3) -> str:
    def format_value(value: object) -> str:
        if pd.isna(value):
            return ""
        if isinstance(value, (float, np.floating)):
            return f"{float(value):.{float_digits}f}"
        return str(value).replace("|", "\\|")

    headers = [str(column) for column in frame.columns]
    rows = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for values in frame.itertuples(index=False, name=None):
        rows.append("| " + " | ".join(format_value(value) for value in values) + " |")
    return "\n".join(rows)


def quality_sensitivity(
    training: pd.DataFrame,
    holdout: pd.DataFrame,
    optimized_weights: Mapping[str, float],
) -> dict[str, object]:
    filtered_training = training[training["startlist_size"] >= 30].copy()
    prediction = build_prediction_frame(filtered_training)
    evaluation = prediction.merge(
        holdout[
            [TARGET_HISTORY_KEY, "race_name", TARGET_COLUMN]
        ].rename(columns={"race_name": "race_name_2026", TARGET_COLUMN: "actual_efficiency"}),
        on=TARGET_HISTORY_KEY,
        how="inner",
    )
    evaluation["optimized_score"] = score_components(evaluation, optimized_weights)
    metrics = metric_row(evaluation, "optimized_score", "optimized_quality_filtered")
    return {
        "minimum_historical_startlist_size": 30,
        "training_rows_retained": len(filtered_training),
        "training_rows_total": len(training),
        "holdout_races_covered": len(evaluation),
        "metrics": metrics,
    }


def render_report(
    summary: dict[str, object],
    metrics: pd.DataFrame,
    subgroups: pd.DataFrame,
    calibration: pd.DataFrame,
    calls: pd.DataFrame,
) -> str:
    optimized = metrics.loc[metrics["model"] == "optimized"].iloc[0]
    best_baseline = metrics.loc[metrics["model"] != "optimized"].sort_values(
        "spearman", ascending=False
    ).iloc[0]
    top_calls = calls.head(10)
    misses = calls.reindex(calls["rank_error"].abs().sort_values(ascending=False).index).head(10)
    weights = summary["optimized_weights"]
    quality = summary["quality_sensitivity"]
    ci = summary["optimized_bootstrap"]
    incremental = summary["optimized_vs_points_only"]
    bottom_actual = float(calibration.iloc[0]["mean_actual_efficiency"])
    top_actual = float(calibration.iloc[-1]["mean_actual_efficiency"])

    lines = [
        "# 2026 Race-Opportunity Holdout Evaluation",
        "",
        "## Decision summary",
        "",
        (
            f"The historical model was evaluated on {int(optimized['races'])} of 149 completed "
            "2026 races that had prior same-category history. Its Spearman rank correlation was "
            f"{optimized['spearman']:.3f} (bootstrap 95% CI "
            f"{ci['spearman_95_ci'][0]:.3f} to {ci['spearman_95_ci'][1]:.3f})."
        ),
        (
            f"The model's top {int(optimized['top_k'])} captured "
            f"{optimized['top_k_value_capture']:.1%} of the efficiency available in the actual "
            f"top {int(optimized['top_k'])}, with {optimized['top_k_precision']:.1%} exact overlap."
        ),
        (
            f"The strongest simple benchmark by rank correlation was {best_baseline['model']} "
            f"at {best_baseline['spearman']:.3f}."
        ),
        (
            f"The optimized model trailed points-only by "
            f"{abs(incremental['observed_difference']):.3f} Spearman; the paired-bootstrap 95% "
            f"interval for optimized minus points-only was "
            f"{incremental['difference_95_ci'][0]:.3f} to "
            f"{incremental['difference_95_ci'][1]:.3f}. This does not establish incremental "
            "predictive value beyond the points structure."
        ),
        (
            f"The score still separated broad opportunity tiers: the top predicted quintile "
            f"averaged {top_actual:.1f} actual efficiency versus {bottom_actual:.1f} in the "
            f"bottom quintile ({top_actual / bottom_actual:.2f}x)."
        ),
        "",
        "## Evaluation design",
        "",
        "- Training and parameter selection used only 2021–2025 editions.",
        "- 2026 remained untouched until the final evaluation.",
        "- A race was eligible only when the same race ID and category appeared in training.",
        "- The primary outcome is 2026 top-10 UCI points divided by observed top-10 field form.",
        "- Rankings are more meaningful than exact score levels because the model is an opportunity ranker.",
        "- The points-only benchmark uses historical top-10-points percentiles without field-strength inputs.",
        "",
        "## Model comparison",
        "",
        markdown_table(metrics.drop(columns="score_column")),
        "",
        "## Selected weights",
        "",
        markdown_table(pd.DataFrame([weights])),
        "",
        "## Subgroup performance",
        "",
        markdown_table(
            subgroups[
                [
                    "dimension",
                    "group",
                    "races",
                    "spearman",
                    "top_k_precision",
                    "top_k_lift_vs_all",
                ]
            ]
        ),
        "",
        "## Score calibration by quintile",
        "",
        "Quintile 5 is the model's most attractive group.",
        "",
        markdown_table(calibration),
        "",
        "## Highest-ranked 2026 calls",
        "",
        markdown_table(top_calls),
        "",
        "## Largest rank misses",
        "",
        markdown_table(misses),
        "",
        "## Data-quality sensitivity",
        "",
        (
            f"Historical extended-startlist coverage is inconsistent: filtering training editions "
            f"to start lists of at least 30 riders retained {quality['training_rows_retained']} of "
            f"{quality['training_rows_total']} rows and covered "
            f"{quality['holdout_races_covered']} 2026 races. On that subset, Spearman was "
            f"{quality['metrics']['spearman']:.3f}."
        ),
        (
            f"{summary['small_historical_startlists']} of {summary['training_rows']} historical "
            f"rows ({summary['small_historical_startlist_rate']:.1%}) contain fewer than 30 riders "
            "in the extended-startlist table."
        ),
        "",
        "This sensitivity is important because many historical FirstCycling extended-startlist pages "
        "contain only a small subset of riders, while 2026 pages are mostly complete. The backtest is "
        "therefore informative about direction and ranking, but its field-strength calibration should "
        "not be treated as production-ready until historical start lists are normalized.",
        "",
        "## Reproduction",
        "",
        "```bash",
        "PYTHONPATH=. python scripts/evaluate_2026_holdout.py",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    args = parse_args()
    training = pd.read_csv(args.train)
    holdout = prepare_holdout(pd.read_csv(args.holdout))

    calibration = calibrate_weights(
        training,
        race_type="All",
        search_iterations=args.search_iterations,
        random_seed=args.seed,
        min_train_years=2,
        min_fold_size=8,
    )
    if not calibration.get("eligible"):
        raise RuntimeError(str(calibration.get("message", "Calibration was not eligible.")))

    optimized_weights = calibration["best"]["weights"]
    prediction = build_prediction_frame(training)
    evaluation = prediction.merge(
        holdout[
            [
                TARGET_HISTORY_KEY,
                "race_name",
                "category",
                "race_type",
                TARGET_COLUMN,
                "top10_points",
                "total_points",
                "avg_top10_field_form",
                "startlist_size",
            ]
        ].rename(
            columns={
                "race_name": "race_name_2026",
                "category": "category_2026",
                "race_type": "race_type_2026",
                TARGET_COLUMN: "actual_efficiency",
                "top10_points": "actual_top10_points",
                "total_points": "actual_total_points",
                "avg_top10_field_form": "actual_avg_top10_field_form",
                "startlist_size": "actual_startlist_size",
            }
        ),
        on=TARGET_HISTORY_KEY,
        how="inner",
    )
    evaluation = add_benchmarks(evaluation, training, optimized_weights)

    model_columns = {
        "optimized": "optimized_score",
        "default_weights": "default_score",
        "historical_mean": "historical_mean_efficiency",
        "previous_edition": "previous_efficiency",
        "category_only": "category_prior_score",
        "points_only": "points_only_score",
        "field_softness_only": "field_only_score",
    }
    metrics = pd.DataFrame(
        [metric_row(evaluation, column, label) for label, column in model_columns.items()]
    ).sort_values("spearman", ascending=False)
    subgroups = subgroup_metrics(evaluation, "optimized_score")
    score_calibration = calibration_table(evaluation, "optimized_score")
    calls = calls_table(evaluation, "optimized_score")
    quality = quality_sensitivity(training, holdout, optimized_weights)
    bootstrap = bootstrap_intervals(
        evaluation,
        "optimized_score",
        iterations=args.bootstrap_iterations,
        seed=args.seed,
    )
    incremental = paired_bootstrap_difference(
        evaluation,
        "optimized_score",
        "points_only_score",
        iterations=args.bootstrap_iterations,
        seed=args.seed + 1,
    )

    summary: dict[str, object] = {
        "training_rows": len(training),
        "training_years": sorted(int(value) for value in training["year"].unique()),
        "holdout_rows": len(holdout),
        "matched_holdout_rows": len(evaluation),
        "unmatched_holdout_rows": len(holdout) - len(evaluation),
        "target": TARGET_COLUMN,
        "optimized_weights": optimized_weights,
        "walk_forward_fold_years": calibration["fold_years"],
        "walk_forward_objective": calibration["best"]["objective"],
        "default_walk_forward_objective": calibration["default"]["objective"],
        "optimized_bootstrap": bootstrap,
        "optimized_vs_points_only": incremental,
        "small_historical_startlists": int((training["startlist_size"] < 30).sum()),
        "small_historical_startlist_rate": float((training["startlist_size"] < 30).mean()),
        "quality_sensitivity": quality,
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    evaluation.to_csv(args.output_dir / "race_level_predictions.csv", index=False)
    metrics.to_csv(args.output_dir / "model_comparison.csv", index=False)
    subgroups.to_csv(args.output_dir / "subgroup_metrics.csv", index=False)
    score_calibration.to_csv(args.output_dir / "score_calibration.csv", index=False)
    calls.to_csv(args.output_dir / "ranked_calls.csv", index=False)
    calibration["best"]["folds"].to_csv(
        args.output_dir / "walk_forward_training_folds.csv", index=False
    )
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    (args.output_dir / "REPORT.md").write_text(
        render_report(summary, metrics, subgroups, score_calibration, calls),
        encoding="utf-8",
    )

    print(json.dumps(summary, indent=2))
    print("\nModel comparison")
    print(metrics.to_string(index=False))


if __name__ == "__main__":
    main()
