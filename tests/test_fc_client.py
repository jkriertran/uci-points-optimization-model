import pandas as pd

from uci_points_model.fc_client import (
    FirstCyclingClient,
    RaceCalendarEntry,
    _summarize_results,
    _summarize_startlist,
)


def test_calendar_parser_accepts_absolute_links_and_current_column_order(monkeypatch) -> None:
    html = """
    <table>
      <tr><th>Date</th><th>Race</th><th>Winner</th><th>CAT</th><th>SLQ</th></tr>
      <tr>
        <td>23.01</td>
        <td><a href="https://firstcycling.com/race.php?r=24922&y=2026">Classica Camp de Morvedre</a></td>
        <td><a href="https://firstcycling.com/rider.php?r=38202">Scaroni Christian</a></td>
        <td>1.1</td>
        <td>C</td>
      </tr>
    </table>
    """
    client = FirstCyclingClient()
    monkeypatch.setattr(client, "fetch_html", lambda *args, **kwargs: html)

    entries = client.get_calendar_entries(
        year=2026,
        categories=("1.1",),
        months=(1,),
    )

    assert len(entries) == 1
    assert entries[0] == RaceCalendarEntry(
        race_id=24922,
        race_name="Classica Camp de Morvedre",
        category="1.1",
        date_label="23.01",
        month=1,
        year=2026,
    )


def test_build_race_edition_record_rolls_stage_points_into_stage_races(monkeypatch) -> None:
    entry = RaceCalendarEntry(
        race_id=42,
        race_name="Test Stage Race",
        category="2.1",
        date_label="01.05",
        month=5,
        year=2025,
    )

    results_html = """
    <html>
      <body>
        <h2>UCI, Stage race, Testland</h2>
        <select name="e">
          <option value="">GC</option>
          <option value="1">Stage: 01</option>
          <option value="2">Stage: 02</option>
        </select>
        <table>
          <tr><th>Pos</th><th>Rider</th><th>Team</th><th>UCI</th></tr>
          <tr><td>1</td><td>GC Winner</td><td>A</td><td>20</td></tr>
          <tr><td>2</td><td>GC Runner-up</td><td>B</td><td>10</td></tr>
        </table>
      </body>
    </html>
    """
    startlist_html = """
    <html>
      <body>
        <table>
          <tr><th>BiB</th><th>Rider</th><th>Starts</th><th>Wins</th><th>Podium</th><th>Top 10</th></tr>
          <tr><td>1</td><td>Rider One</td><td>10</td><td>2</td><td>4</td><td>6</td></tr>
          <tr><td>2</td><td>Rider Two</td><td>8</td><td>1</td><td>2</td><td>5</td></tr>
        </table>
      </body>
    </html>
    """
    stage_1_html = """
    <html>
      <body>
        <table>
          <tr><th>Pos</th><th>Rider</th><th>Team</th><th>UCI</th></tr>
          <tr><td>1</td><td>Stage Winner</td><td>A</td><td>14</td></tr>
          <tr><td>2</td><td>Stage Runner-up</td><td>B</td><td>5</td></tr>
          <tr><td>3</td><td>Stage Third</td><td>C</td><td>0</td></tr>
        </table>
      </body>
    </html>
    """
    stage_2_html = """
    <html>
      <body>
        <table>
          <tr><th>Pos</th><th>Rider</th><th>Team</th><th>UCI</th></tr>
          <tr><td>1</td><td>Second Stage Winner</td><td>A</td><td>14</td></tr>
          <tr><td>2</td><td>Second Stage Runner-up</td><td>B</td><td>5</td></tr>
        </table>
      </body>
    </html>
    """

    def fake_fetch_html(path: str, params: dict[str, object] | None = None) -> str:
        params = params or {}
        if params.get("k") == 9:
            return startlist_html
        if params.get("e") == "1":
            return stage_1_html
        if params.get("e") == "2":
            return stage_2_html
        return results_html

    client = FirstCyclingClient()
    monkeypatch.setattr(client, "fetch_html", fake_fetch_html)

    record = client.build_race_edition_record(entry)

    assert record["race_type"] == "Stage race"
    assert record["gc_top10_points"] == 30.0
    assert record["stage_top10_points"] == 38.0
    assert record["top10_points"] == 68.0
    assert record["winner_points"] == 48.0
    assert record["total_points"] == 68.0
    assert record["stage_count"] == 2
    assert record["stage_pages_parsed"] == 2
    assert record["stage_pages_missing"] == 0
    assert record["stage_points_share"] == 38.0 / 68.0


def test_fetch_html_uses_firecrawl_after_block(monkeypatch) -> None:
    class DirectResponse:
        status_code = 403
        url = "https://firstcycling.com/race.php?r=42&y=2026"
        text = "blocked"

        def raise_for_status(self) -> None:
            raise AssertionError("direct response should fall back before raise_for_status")

    class FirecrawlResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"success": True, "data": {"rawHtml": "<html><body>ok</body></html>"}}

    client = FirstCyclingClient(firecrawl_api_key="test-key")
    monkeypatch.setattr(client.scraper, "get", lambda *args, **kwargs: DirectResponse())

    captured: dict[str, object] = {}

    def fake_post(url: str, **kwargs: object) -> FirecrawlResponse:
        captured["url"] = url
        captured.update(kwargs)
        return FirecrawlResponse()

    monkeypatch.setattr("uci_points_model.fc_client.requests.post", fake_post)

    html = client.fetch_html("race.php", params={"r": 42, "y": 2026})

    assert html == "<html><body>ok</body></html>"
    assert captured["url"] == "https://api.firecrawl.dev/v2/scrape"
    assert captured["json"] == {
        "url": "https://firstcycling.com/race.php?r=42&y=2026",
        "formats": ["rawHtml"],
        "onlyMainContent": False,
        "proxy": "enhanced",
    }


def test_fetch_html_keeps_direct_response_when_available(monkeypatch) -> None:
    class DirectResponse:
        status_code = 200
        url = "https://firstcycling.com/race.php?r=42&y=2026"
        text = "<html>direct</html>"

        def raise_for_status(self) -> None:
            return None

    client = FirstCyclingClient(firecrawl_api_key="test-key")
    monkeypatch.setattr(client.scraper, "get", lambda *args, **kwargs: DirectResponse())

    assert client.fetch_html("race.php", params={"r": 42, "y": 2026}) == "<html>direct</html>"


def test_force_firecrawl_skips_direct_request(monkeypatch) -> None:
    class FirecrawlResponse:
        status_code = 200
        headers: dict[str, str] = {}

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"data": {"rawHtml": "<html>forced</html>"}}

    client = FirstCyclingClient(
        firecrawl_api_key="test-key",
        force_firecrawl=True,
    )
    monkeypatch.setattr(
        client.scraper,
        "get",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("direct FirstCycling request should not run")
        ),
    )
    captured: dict[str, object] = {}

    def fake_post(url: str, **kwargs: object) -> FirecrawlResponse:
        captured["payload"] = kwargs["json"]
        return FirecrawlResponse()

    monkeypatch.setattr("uci_points_model.fc_client.requests.post", fake_post)

    html = client.fetch_html("race.php", params={"r": 42, "y": 2026})

    assert html == "<html>forced</html>"
    assert captured["payload"]["url"] == "https://firstcycling.com/race.php?r=42&y=2026"


def test_firecrawl_retries_rate_limit(monkeypatch) -> None:
    class RateLimitedResponse:
        status_code = 429
        headers = {"Retry-After": "0"}

        def raise_for_status(self) -> None:
            raise AssertionError("retryable response should retry before raising")

    class SuccessResponse:
        status_code = 200
        headers: dict[str, str] = {}

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"data": {"rawHtml": "<html>recovered</html>"}}

    responses = iter([RateLimitedResponse(), SuccessResponse()])
    client = FirstCyclingClient(
        firecrawl_api_key="test-key",
        force_firecrawl=True,
        max_firecrawl_attempts=2,
    )
    monkeypatch.setattr(
        "uci_points_model.fc_client.requests.post",
        lambda *args, **kwargs: next(responses),
    )

    assert client.fetch_html("race.php", params={"r": 42}) == "<html>recovered</html>"


def test_summaries_accept_multilevel_historical_table_headers() -> None:
    results_df = pd.DataFrame(
        [
            [1, "Winner", "Team A", 20],
            [2, "Runner-up", "Team B", 10],
        ],
        columns=pd.MultiIndex.from_tuples(
            [
                ("Result", "Pos"),
                ("Rider", "Rider"),
                ("Team", "Team"),
                ("Points", "UCI"),
            ]
        ),
    )
    startlist_df = pd.DataFrame(
        [
            ["Rider One", 10, 2, 4, 6],
            ["Rider Two", 8, 1, 2, 5],
        ],
        columns=pd.MultiIndex.from_tuples(
            [
                ("Rider", "Rider"),
                ("Career", "Starts"),
                ("Career", "Wins"),
                ("Career", "Podium"),
                ("Career", "Top 10"),
            ]
        ),
    )

    results = _summarize_results(results_df)
    startlist = _summarize_startlist(startlist_df)

    assert results["winner_points"] == 20.0
    assert results["total_points"] == 30.0
    assert startlist["total_startlist_starts"] == 18.0
    assert startlist["total_startlist_wins"] == 3.0
