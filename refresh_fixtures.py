"""Daily refresh of cup and European fixtures into data/fixtures_ext.json.

    python refresh_fixtures.py            # refresh now
    python refresh_fixtures.py --test     # one call, prints what the free plan returns

Source order: API-Football (needs API_FOOTBALL_KEY), then TheSportsDB.
About 10 requests per run (2 per competition), inside API-Football's free 100 a day.
If every source fails, the previous file is kept and the error is returned.

Optional: data/cup_rounds.json adds dates for rounds not drawn yet, e.g.
    [{"competition": "FA Cup", "round": "Quarter-finals", "round_index": 5, "date": "2027-03-06T15:00:00Z"}]
"""
import json
import os
import sys
from datetime import datetime, timezone

import requests

from fplcore import settings as S

AF_BASE = "https://v3.football.api-sports.io"
TSDB_BASE = "https://www.thesportsdb.com/api/v1/json"
TIMEOUT = 20


# ── API-Football ─────────────────────────────────────────────────────────────

def _af_get(path, params):
    r = requests.get(AF_BASE + path, params=params, headers={"x-apisports-key": S.API_FOOTBALL_KEY}, timeout=TIMEOUT)
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(f"API-Football: {body['errors']}")
    return body.get("response", [])


def fetch_api_football():
    if not S.API_FOOTBALL_KEY:
        raise RuntimeError("API_FOOTBALL_KEY is not set")
    matches, rounds = [], []
    for comp, ids in S.COMPETITIONS.items():
        lid = ids["api_football"]
        round_rows = _af_get("/fixtures/rounds", {"league": lid, "season": S.SEASON, "dates": "true"})
        order = {}
        for i, row in enumerate(round_rows):
            name = row["round"] if isinstance(row, dict) else row
            order[name] = i
            dates = row.get("dates") if isinstance(row, dict) else None
            if dates:
                rounds.append({"competition": comp, "round": name, "round_index": i, "date": f"{dates[0]}T15:00:00Z"})
        for fx in _af_get("/fixtures", {"league": lid, "season": S.SEASON}):
            home, away = fx["teams"]["home"], fx["teams"]["away"]
            status = fx["fixture"]["status"]["short"]
            winner = "home" if home.get("winner") else "away" if away.get("winner") else None
            rnd = fx["league"]["round"]
            matches.append({
                "competition": comp, "round": rnd, "round_index": order.get(rnd, 0),
                "date": fx["fixture"].get("date"),
                "home": home["name"], "away": away["name"],
                "status": "FT" if status in ("FT", "AET", "PEN") else status,
                "winner": winner,
            })
    return matches, rounds


# ── TheSportsDB ──────────────────────────────────────────────────────────────

def fetch_thesportsdb():
    season = f"{S.SEASON}-{S.SEASON + 1}"
    matches = []
    for comp, ids in S.COMPETITIONS.items():
        url = f"{TSDB_BASE}/{S.THESPORTSDB_KEY}/eventsseason.php"
        r = requests.get(url, params={"id": ids["thesportsdb"], "s": season}, timeout=TIMEOUT)
        r.raise_for_status()
        for ev in (r.json() or {}).get("events") or []:
            hs, as_ = ev.get("intHomeScore"), ev.get("intAwayScore")
            done = (ev.get("strStatus") or "").upper() in ("FT", "MATCH FINISHED", "AET", "PEN")
            winner = None
            if done and hs is not None and as_ is not None and hs != as_:
                winner = "home" if int(hs) > int(as_) else "away"
            date = ev.get("strTimestamp") or (f"{ev['dateEvent']}T{ev.get('strTime') or '15:00:00'}Z" if ev.get("dateEvent") else None)
            matches.append({
                "competition": comp, "round": str(ev.get("intRound") or ""),
                "round_index": int(ev.get("intRound") or 0),
                "date": date, "home": ev.get("strHomeTeam"), "away": ev.get("strAwayTeam"),
                "status": "FT" if done else "NS", "winner": winner,
            })
    return matches, []


# ── Refresh ──────────────────────────────────────────────────────────────────

def _manual_rounds():
    path = os.path.join(S.DATA_DIR, "cup_rounds.json")
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    return []


def refresh(path=S.EXT_FIXTURES_FILE):
    errors = []
    for name, fn in (("api-football", fetch_api_football), ("thesportsdb", fetch_thesportsdb)):
        try:
            matches, rounds = fn()
        except Exception as e:           # keep going to the next source
            errors.append(f"{name}: {e}")
            continue
        if not matches:
            errors.append(f"{name}: no matches returned for season {S.SEASON}")
            continue
        known = {(r["competition"], r["round"]) for r in rounds}
        rounds += [r for r in _manual_rounds() if (r["competition"], r["round"]) not in known]
        out = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "source": name, "season": S.SEASON, "matches": matches, "rounds": rounds, "errors": errors}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(out, fh, indent=1)
        os.replace(tmp, path)
        return {"ok": True, "source": name, "matches": len(matches), "rounds": len(rounds), "errors": errors}
    return {"ok": False, "errors": errors, "kept": os.path.exists(path)}


def needs_refresh(path=S.EXT_FIXTURES_FILE):
    """True when the file is missing or was fetched on an earlier UTC day."""
    if not os.path.exists(path):
        return True
    try:
        with open(path) as fh:
            fetched = json.load(fh).get("fetched_at")
        return not fetched or fetched[:10] < datetime.now(timezone.utc).date().isoformat()
    except Exception:
        return True


def test_call():
    """One API-Football call: does the free plan return this season?"""
    rows = _af_get("/fixtures", {"league": S.COMPETITIONS["FA Cup"]["api_football"], "season": S.SEASON})
    print(f"API-Football FA Cup {S.SEASON}/{S.SEASON + 1}: {len(rows)} fixtures returned")
    for fx in rows[:3]:
        print(" ", fx["fixture"]["date"], fx["league"]["round"], fx["teams"]["home"]["name"], "v", fx["teams"]["away"]["name"])
    return len(rows)


if __name__ == "__main__":
    if "--test" in sys.argv:
        try:
            n = test_call()
            sys.exit(0 if n else 1)
        except Exception as e:
            print("Test call failed:", e)
            sys.exit(1)
    print(json.dumps(refresh(), indent=1))
