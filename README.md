# FF Model — FPL dashboard

Flask + vanilla JS dashboard for Fantasy Premier League 2026/27.

## Run

```
pip install -r requirements.txt
python app.py                 # opens http://127.0.0.1:5000
```

Render: `Procfile` runs gunicorn with a 300 s timeout (the first load of a
gameweek fetches every player's history, then it is cached on disk).

## Where things are

| Path | What it does |
| --- | --- |
| `fplcore/fpl_client.py` | FPL API with a per-gameweek disk cache in `data/cache/` |
| `fplcore/fixtures.py` | Chance each fixture is played in each GW (cup clashes, cup progression, rescheduling) |
| `fplcore/maths.py` | Expected points per player per fixture and per GW |
| `fplcore/optimiser.py` | Squad builder and transfer planner (PuLP 2.9 + CBC) |
| `fplcore/planner.py` | Season Planner board, GW-by-GW to GW38 |
| `fplcore/settings.py`, `fplcore/scoring.py` | Every tuning number and FPL points rule |
| `refresh_fixtures.py` | Daily pull of FA Cup, EFL Cup and UEFA fixtures into `data/fixtures_ext.json` |
| `replay.py` | Re-runs past GWs and scores the model against actual points |
| `api_v2.py` | New routes under `/api/v2` |
| `static/v2.js`, `static/planner.js` | New views: My Team, Players, Fixtures, Squad Builder, Model Check, Season Planner |
| `app.py`, `static/app.js` | Original dashboard; its tabs now sit under Legacy |

## Cup and European fixtures

Set a free API-Football key, then check the free plan covers this season:

```
set API_FOOTBALL_KEY=your-key        (Windows; export on Linux/Mac)
python refresh_fixtures.py --test
python refresh_fixtures.py
```

The app refreshes the file once a day on its own after that. Without a key it
falls back to TheSportsDB, and without either it shows only postponements the
league has already confirmed. Optional `data/cup_rounds.json` adds dates for
cup rounds not drawn yet.

## Checks

```
python -m pytest -q           # 40 tests, no network needed (synthetic season)
python replay.py --from 6     # live data: new xPts vs old composite and projection
```
