"""FPL API client with a disk cache keyed by gameweek.

bootstrap-static and fixtures are refetched when older than LIVE_TTL (prices,
injuries and kick-off times change daily). element-summary histories only
change when a gameweek finishes, so they are cached per finished GW and
fetched once.
"""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import settings as S

BASE = "https://fantasy.premierleague.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0 (FF Model)"}
LIVE_TTL = 15 * 60
_session = requests.Session()
_session.headers.update(HEADERS)


def _read(path, max_age=None):
    if not os.path.exists(path):
        return None
    if max_age is not None and time.time() - os.path.getmtime(path) > max_age:
        return None
    with open(path) as fh:
        return json.load(fh)


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def get(path, cache_file=None, max_age=None):
    if cache_file:
        hit = _read(cache_file, max_age)
        if hit is not None:
            return hit
    r = _session.get(BASE + path, timeout=20)
    r.raise_for_status()
    data = r.json()
    if cache_file:
        _write(cache_file, data)
    return data


def bootstrap():
    return get("/bootstrap-static/", os.path.join(S.CACHE_DIR, "bootstrap.json"), LIVE_TTL)


def fixtures():
    return get("/fixtures/", os.path.join(S.CACHE_DIR, "fixtures.json"), LIVE_TTL)


def last_finished_gw(boot):
    done = [e["id"] for e in boot["events"] if e.get("finished")]
    return max(done) if done else 0


def current_gw(boot):
    for flag in ("is_next", "is_current"):
        e = next((e for e in boot["events"] if e.get(flag)), None)
        if e:
            return e["id"]
    return last_finished_gw(boot) + 1


def histories(boot, player_ids=None, workers=8):
    """{player_id: history rows}, cached per last finished GW."""
    gw = last_finished_gw(boot)
    folder = os.path.join(S.CACHE_DIR, f"gw{gw:02d}", "history")
    ids = player_ids or [e["id"] for e in boot["elements"] if (e.get("minutes") or 0) > 0]

    def one(pid):
        try:
            d = get(f"/element-summary/{pid}/", os.path.join(folder, f"{pid}.json"))
            return pid, d.get("history", [])
        except Exception:
            return pid, []

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(pool.map(one, ids))


def entry_picks(team_id, gw):
    return get(f"/entry/{team_id}/event/{gw}/picks/")


def entry(team_id):
    return get(f"/entry/{team_id}/")
