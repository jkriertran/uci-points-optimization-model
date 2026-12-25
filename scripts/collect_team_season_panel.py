"""Archive official year-end rankings and top-40 team contribution lists, 2019–2026.

The cohort is chosen independently within each predictor season, not from today's
teams. Contribution lists are counted scorers, NOT complete registered rosters.
"""
import concurrent.futures
from datetime import datetime
import json
from pathlib import Path
import time
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'analysis/next_season_teams/raw'
BASE = 'https://dataride.uci.ch/iframe/'


def fetch(name, endpoint, payload, post=False):
    path = OUT / (name + '.json')
    if path.exists():
        return json.loads(path.read_text())
    for attempt in range(3):
        try:
            r = (requests.post(BASE + endpoint, data=payload, timeout=60) if post else
                 requests.get(BASE + endpoint, params=payload, timeout=60))
            r.raise_for_status()
            data = r.json()
            path.write_text(json.dumps(data, ensure_ascii=False))
            return data
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    seasons = fetch('seasons', 'GetDisciplineSeasons/', {'disciplineId': 10})
    contexts = []
    tasks = []
    for year in range(2019, 2027):
        season = next(x for x in seasons if int(x['Year']) == year)
        moments = fetch(f'moments_{year}', 'GetRankingMoments/',
                        dict(disciplineId=10, disciplineSeasonId=season['Id'], rankingId=238))
        dated = [(datetime.strptime(x['Name'], '%d/%m/%Y'), x) for x in moments if x['Id'] > 0]
        date, moment = max(dated, key=lambda x: x[0])
        assert date.year == year, (year, date)
        context = dict(year=year, season_id=season['Id'], moment_id=moment['Id'], ranking_date=date.date().isoformat())
        contexts.append(context)
        payload = dict(rankingId=238, disciplineId=10, rankingTypeId=2,
                       page=1, pageSize=500, skip=0, take=500)
        payload['filter[logic]'] = 'and'
        for i, (key, value) in enumerate([('RaceTypeId', 0), ('CategoryId', 22),
                ('SeasonId', season['Id']), ('MomentId', moment['Id']),
                ('CountryId', ''), ('IndividualName', ''), ('TeamName', '')]):
            payload[f'filter[filters][{i}][field]'] = key
            payload[f'filter[filters][{i}][value]'] = value
        ranking = fetch(f'rankings_{year}', 'ObjectRankings/', payload, True)
        assert len(ranking['data']) == ranking['total'], 'Ranking pagination incomplete'
        selected = [r for r in ranking['data'] if int(r['Rank']) <= 40]
        print(year, context['ranking_date'], 'ranking rows', len(ranking['data']), 'selected', len(selected), flush=True)
        for team in selected:
            obj = team['ObjectId']
            p = dict(objectId=obj, groupId=1, momentId=moment['Id'], rankingTypeId=2,
                     rankingId=238, disciplineSeasonId=season['Id'], disciplineId=10,
                     categoryId=22, raceTypeId=0, page=1, pageSize=200, skip=0, take=200)
            tasks.append((f'riders_{year}_{obj}', 'RidersResults/', p, True))
    (OUT.parent / 'source_contexts.json').write_text(json.dumps(contexts, indent=2))
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(fetch, *task): task[0] for task in tasks}
        for i, f in enumerate(concurrent.futures.as_completed(futures), 1):
            try:
                result = f.result()
                if len(result.get('data', [])) != result.get('total', len(result.get('data', []))):
                    raise ValueError('Contribution pagination incomplete')
            except Exception as exc:
                errors.append(dict(source=futures[f], error=str(exc)))
            if i % 20 == 0:
                print(f'{i}/{len(tasks)} contribution lists processed; errors={len(errors)}', flush=True)
    (OUT.parent / 'collection_errors.json').write_text(json.dumps(errors, indent=2))
    if errors:
        raise RuntimeError(errors)


if __name__ == '__main__':
    main()
