import hashlib, json, os, re
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs
import pandas as pd
import requests
from bs4 import BeautifulSoup

source = Path(os.environ["RUNNER_TOOL_CACHE"]) / "uci-checkpoints/team-results-v2/rider_race_results_2026.csv"
out = Path(os.environ["RUNNER_TOOL_CACHE"]) / "uci-checkpoints/negative-audit-v1"
out.mkdir(parents=True, exist_ok=True)
data = pd.read_csv(source, dtype={"rider_id": str})
negative = data[pd.to_numeric(data.uci_points, errors="coerce") < 0]
if negative.empty:
    raise RuntimeError("No negative rows found; verify checkpoint input")
results = []
for i, (url, group) in enumerate(negative.groupby("source_url"), 1):
    digest = hashlib.sha256(url.encode()).hexdigest()
    html_path = out / (digest + ".html")
    error = ""
    candidates = {}
    try:
        response = requests.post("https://api.firecrawl.dev/v2/scrape",
            headers={"Authorization": "Bearer " + os.environ["FIRECRAWL_API_KEY"]},
            json={"url": url, "formats": ["rawHtml"], "onlyMainContent": False,
                  "proxy": "enhanced", "maxAge": 0}, timeout=180)
        response.raise_for_status()
        html = response.json().get("data", {}).get("rawHtml")
        if not html:
            raise ValueError("No raw HTML returned")
        html_path.write_text(html)
        soup = BeautifulSoup(html, "html.parser")
        for table in soup.find_all("table"):
            heads = [re.sub(r"[^a-z]", "", th.get_text().lower()) for th in table.find_all("th")]
            if not {"rider", "team", "uci"}.issubset(heads):
                continue
            for tr in table.find_all("tr"):
                cells = tr.find_all("td", recursive=False)
                if len(cells) != len(heads):
                    continue
                rider = cells[heads.index("rider")]
                links = [a for a in rider.find_all("a", href=True) if "rider.php" in a["href"]]
                if len(links) != 1:
                    continue
                rider_id = parse_qs(urlparse(links[0]["href"]).query).get("r", [""])[0]
                cell = cells[heads.index("uci")]
                raw = cell.get_text(" ", strip=True)
                normalized = raw.replace("\u2212", "-").replace("\xa0", "").replace(" ", "").replace(",", ".")
                value = float(normalized) if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", normalized) else None
                candidates.setdefault(rider_id, []).append((value, raw, str(cell), links[0].get_text(" ", strip=True)))
    except Exception as exc:
        error = type(exc).__name__ + ": " + str(exc)
    for row in group.to_dict("records"):
        rider_id = str(row["rider_id"]).removesuffix(".0")
        matches = candidates.get(rider_id, [])
        status = "unreadable" if error else "missing_or_ambiguous"
        record = {k: row[k] for k in ["race_id","year","race_name","stage_id","rider_id","rider_name","uci_points","source_url"]}
        if len(matches) == 1:
            value, raw, cell, rider_name = matches[0]
            status = "verified" if value == row["uci_points"] else "mismatch"
            record.update(source_value=value, source_cell_text=raw, source_cell_html=cell, source_rider_name=rider_name)
        record.update(status=status, error=error, evidence_file=html_path.name,
                      checked_at_utc=datetime.now(timezone.utc).isoformat())
        results.append(record)
    pd.DataFrame(results).to_csv(out / "negative_points_audit.csv", index=False)
    print(f"{i}/{negative.source_url.nunique()} pages: " + str(pd.Series([r["status"] for r in results]).value_counts().to_dict()), flush=True)
summary = {"rows": len(results), "pages": negative.source_url.nunique(),
           "status_counts": pd.Series([r["status"] for r in results]).value_counts().to_dict(),
           "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
           "scope": "Source cell agreement only; does not establish sanction reason"}
(out / "summary.json").write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
