"""Repair the previously omitted Dunkirk stage from independently parsed source tables."""
import json
import os
from pathlib import Path
from bs4 import BeautifulSoup
import pandas as pd
from uci_points_model.fc_client import (
    FirstCyclingClient, RaceCalendarEntry, _find_table_with_headers,
    _html_table_to_dataframe, _summarize_results, _combine_event_results,
)


def main():
    path = Path("data/race_editions_snapshot.csv")
    frame = pd.read_csv(path)
    mask = frame.race_id.eq(175) & frame.year.eq(2026)
    assert mask.sum() == 1
    old = frame.loc[mask].iloc[0]
    if int(old.stage_pages_missing) == 0:
        print("Dunkirk snapshot already complete")
        return
    client = FirstCyclingClient(force_firecrawl=True, firecrawl_delay_seconds=2)
    original_fetch = client.fetch_html
    evidence = Path(os.environ.get("RUNNER_TOOL_CACHE", "/tmp")) / "uci-checkpoints/dunkirk-repair"
    evidence.mkdir(parents=True, exist_ok=True)
    def fetch(path, params=None):
        html = original_fetch(path, params=params)
        (evidence / f"175_2026_{(params or {}).get('e', 'gc')}.html").write_text(html)
        return html
    client.fetch_html = fetch
    soup = BeautifulSoup(client.fetch_html("race.php", params={"r": 175, "y": 2026}), "html.parser")
    table = _find_table_with_headers(soup, {"Pos", "Rider", "Team", "UCI"})
    if table is None:
        raise ValueError("Missing GC table")
    gc = _summarize_results(_html_table_to_dataframe(table))
    entry = RaceCalendarEntry(175, str(old.race_name), str(old.category), str(old.date_label), int(old.month), 2026)
    stages = client._summarize_stage_results(entry, soup)
    if stages["stage_pages_missing"] or stages["stage_pages_parsed"] != 5:
        raise ValueError("Dunkirk source still incomplete")
    metrics = _combine_event_results(gc, stages)
    for key, value in metrics.items():
        frame.loc[mask, key] = value
    for column, numerator, denominator in [
        ("finish_rate", "finishers", "startlist_size"),
        ("points_per_top10_form", "top10_points", "top10_field_form"),
        ("points_per_total_form", "total_points", "total_field_form"),
    ]:
        frame.loc[mask, column] = frame.loc[mask, numerator] / frame.loc[mask, denominator].replace(0, float("nan"))
    frame.to_csv(path, index=False)
    holdout_path = Path("data/race_editions_2026_holdout.csv")
    holdout = pd.read_csv(holdout_path)
    selected = holdout.race_id.eq(175) & holdout.year.eq(2026)
    for column in holdout.columns.intersection(frame.columns):
        holdout.loc[selected, column] = frame.loc[mask, column].iloc[0]
    holdout.to_csv(holdout_path, index=False)
    report = {"race_id": 175, "year": 2026, "old_total_points": float(old.total_points),
              "new_total_points": metrics["total_points"], "stage_pages_parsed": stages["stage_pages_parsed"],
              "source_url": "https://firstcycling.com/race.php?r=175&y=2026"}
    Path("data/race_results_repair_2026.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
