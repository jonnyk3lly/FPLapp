"""New API on the rebuilt core. Lives beside the old routes until switch-over.

GET  /api/v2/fixtures            P(fixture in GW), club blank/double chances, predicted moves
POST /api/v2/refresh_fixtures    pull cup and European fixtures now
GET  /api/v2/xpts?horizon=6      expected points per player per GW (+ next-GW breakdown)
POST /api/v2/optimise            squad builder / transfer planner (see fplcore/optimiser.py)
POST /api/v2/planner             season planner board to GW38 (see fplcore/planner.py)
GET/POST/DELETE /api/v2/plans    saved plans per team, in data/plans.json
"""
import json
import os
import threading
import time

from flask import Blueprint, jsonify, request

import refresh_fixtures as RF
from fplcore import fixtures as FX
from fplcore import fpl_client as C
from fplcore import maths as M
from fplcore import optimiser as O
from fplcore import planner as P
from fplcore import settings as S

bp = Blueprint("v2", __name__, url_prefix="/api/v2")
_memo = {"key": None, "data": None, "ts": 0}
_lock = threading.Lock()
MEMO_TTL = 10 * 60


def _maybe_refresh_feed():
    """First request of the day refreshes the cup feed in the background."""
    if RF.needs_refresh():
        threading.Thread(target=RF.refresh, daemon=True).start()


def _state(horizon):
    boot, fixtures = C.bootstrap(), C.fixtures()
    gw = C.current_gw(boot)
    ext = FX.load_external()
    key = (C.last_finished_gw(boot), gw, ext.get("fetched_at"), horizon)
    with _lock:
        if _memo["key"] == key and time.time() - _memo["ts"] < MEMO_TTL:
            return _memo["data"]
    cal = FX.build_calendar(boot, fixtures, ext, gw)
    gws = [g for g in range(gw, gw + horizon) if g <= 38]
    hist = C.histories(boot)
    model, strengths = M.build_model(boot["elements"], hist, fixtures, cal["probs"], gws)
    data = {"boot": boot, "fixtures": fixtures, "gw": gw, "gws": gws, "cal": cal,
            "model": model, "strengths": strengths}
    with _lock:
        _memo.update(key=key, data=data, ts=time.time())
    return data


def _players(st):
    teams = {t["id"]: t for t in st["boot"]["teams"]}
    out = []
    for e in st["boot"]["elements"]:
        m = st["model"].get(e["id"])
        if not m:
            continue
        out.append({"id": e["id"], "name": e["web_name"], "pos": m["pos"], "team": e["team"],
                    "team_name": teams[e["team"]]["short_name"], "price": e["now_cost"],
                    "xpts": m["xpts"], "minutes": m["minutes"], "rates": m["rates"],
                    "status": e.get("status"), "chance": e.get("chance_of_playing_next_round"),
                    "news": e.get("news") or "", "ownership": float(e.get("selected_by_percent") or 0),
                    "form": float(e.get("form") or 0), "total_points": e.get("total_points", 0),
                    "season_minutes": e.get("minutes", 0)})
    return out


@bp.errorhandler(Exception)
def _err(e):
    status = 400 if isinstance(e, (O.OptimiserError, ValueError)) else 500
    return jsonify({"error": str(e)}), status


@bp.get("/fixtures")
def fixtures_view():
    _maybe_refresh_feed()
    st = _state(int(request.args.get("horizon", 6)))
    teams = {t["id"]: t["short_name"] for t in st["boot"]["teams"]}
    fx = {f["id"]: f for f in st["fixtures"]}
    moves = [{**m, "home": teams[fx[m["fixture"]]["team_h"]], "away": teams[fx[m["fixture"]]["team_a"]]}
             for m in st["cal"]["moves"]]
    clubs = {teams[tid]: by_gw for tid, by_gw in st["cal"]["teams"].items()}
    # Ticker: each club's fixtures per GW with chance played, expected goals
    # for and against, and clean-sheet chance (Poisson P(0)).
    from math import exp
    ticker = {teams[t]: {g: [] for g in st["gws"]} for t in teams}
    for fid, by_gw in st["cal"]["probs"].items():
        f = fx[fid]
        for g, p in by_gw.items():
            if g not in st["gws"]:
                continue
            for team, opp, home in ((f["team_h"], f["team_a"], True), (f["team_a"], f["team_h"], False)):
                lam_for, lam_against, _ = M.fixture_lambdas(team, opp, home, st["strengths"])
                ticker[teams[team]][g].append({"opp": teams[opp], "home": home, "p": round(p, 3),
                                               "xg_for": round(lam_for, 2), "xg_against": round(lam_against, 2),
                                               "cs": round(exp(-lam_against), 3)})
    names = {t["short_name"]: t["name"] for t in st["boot"]["teams"]}
    return jsonify({"gw": st["gw"], "gws": st["gws"], "feed": st["cal"]["feed"], "moves": moves,
                    "clubs": clubs, "ticker": ticker, "names": names})


@bp.post("/refresh_fixtures")
def refresh_view():
    res = RF.refresh()
    with _lock:
        _memo["key"] = None
    return jsonify(res), (200 if res.get("ok") else 502)


@bp.get("/xpts")
def xpts_view():
    st = _state(int(request.args.get("horizon", 6)))
    players = _players(st)
    nxt = st["gws"][0]
    for p in players:
        fx = st["model"][p["id"]]["fixtures"]
        p["next"] = [{"fixture": fid, **v} for fid, v in fx.items()
                     if st["cal"]["probs"].get(fid, {}).get(nxt)]
    players.sort(key=lambda p: -p["xpts"].get(nxt, 0))
    return jsonify({"gw": nxt, "gws": st["gws"], "players": players})


@bp.post("/optimise")
def optimise_view():
    body = request.get_json(force=True) or {}
    mode = body.get("mode", "wildcard")
    horizon = int(body.get("horizon") or O.S.PRESETS.get(mode, {}).get("horizon", 6))
    st = _state(max(horizon, 1))
    players = _players(st)
    owned, sell = [], {}
    opts = {k: body[k] for k in O.DEFAULTS if k in body}
    team_id = body.get("team_id")
    if team_id:
        last = C.last_finished_gw(st["boot"]) or st["gw"]
        picks = C.entry_picks(int(team_id), last)
        owned = [p["element"] for p in picks["picks"]]
        hist = picks.get("entry_history", {})
        opts.setdefault("bank", hist.get("bank", 0))
        # Public API has no selling prices; current price is used (can overstate by up to half a rise).
        sell = {p["id"]: p["price"] for p in players if p["id"] in owned}
    res = O.optimise(players, st["gws"], owned=owned, sell_prices=sell, opts=opts)
    names = {p["id"]: p for p in players}
    for opt in res["options"]:
        for step in opt["plan"]:
            step["names"] = {i: names[i]["name"] for i in step["squad"] + step.get("out", []) if i in names}
    return jsonify(res)


# ── Season planner ───────────────────────────────────────────────────────────

def _my_squad(boot, team_id):
    """Current squad and bank from the last finished GW's picks (the public API
    shows moves made since only after the next deadline)."""
    last = C.last_finished_gw(boot)
    picks = C.entry_picks(int(team_id), last)
    return [p["element"] for p in picks["picks"]], picks.get("entry_history", {}).get("bank", 0)


@bp.post("/planner")
def planner_view():
    body = request.get_json(force=True) or {}
    _maybe_refresh_feed()
    boot, fixtures = C.bootstrap(), C.fixtures()
    hist = C.histories(boot)
    ext = FX.load_external()
    if body.get("team_id"):
        owned, bank = _my_squad(boot, body["team_id"])
    elif body.get("squad"):
        owned, bank = [int(i) for i in body["squad"]], int(body.get("bank", 0))
    else:
        return jsonify({"error": "Give team_id or squad"}), 400
    if "bank" in body and body["bank"] is not None:
        bank = int(body["bank"])
    board = P.build_board(boot, fixtures, hist, ext, owned, bank=bank,
                          free_transfers=int(body.get("free_transfers") or 1),
                          plan_horizon=int(body.get("plan_horizon") or 6), plan=body.get("plan") or {})
    board["players"] = [{"id": e["id"], "name": e["web_name"], "pos": "GDMF"[e["element_type"] - 1],
                         "team": e["team"], "price": e["now_cost"]} for e in boot["elements"]]
    board["teams"] = {t["id"]: t["short_name"] for t in boot["teams"]}
    return jsonify(board)


PLANS_FILE = os.path.join(S.DATA_DIR, "plans.json")


def _load_plans():
    if not os.path.exists(PLANS_FILE):
        return {}
    with open(PLANS_FILE) as fh:
        return json.load(fh)


def _save_plans(plans):
    os.makedirs(os.path.dirname(PLANS_FILE), exist_ok=True)
    tmp = PLANS_FILE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(plans, fh, indent=1)
    os.replace(tmp, PLANS_FILE)


@bp.get("/plans")
def plans_list():
    team = str(request.args.get("team_id", ""))
    return jsonify(_load_plans().get(team, {}))


@bp.post("/plans")
def plans_save():
    body = request.get_json(force=True) or {}
    team, name = str(body.get("team_id", "")), (body.get("name") or "").strip()[:40]
    if not team or not name:
        return jsonify({"error": "team_id and name are needed"}), 400
    with _lock:
        plans = _load_plans()
        team_plans = plans.setdefault(team, {})
        if name not in team_plans and len(team_plans) >= 3:
            return jsonify({"error": "Three plans per team: delete one first"}), 400
        team_plans[name] = {**(body.get("plan") or {}), "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        _save_plans(plans)
    return jsonify(team_plans)


@bp.delete("/plans")
def plans_delete():
    team, name = str(request.args.get("team_id", "")), request.args.get("name", "")
    with _lock:
        plans = _load_plans()
        plans.get(team, {}).pop(name, None)
        _save_plans(plans)
    return jsonify(plans.get(team, {}))


# ── My Team (next gameweek) ──────────────────────────────────────────────────

@bp.post("/myteam")
def myteam_view():
    body = request.get_json(force=True) or {}
    st = _state(6)
    if body.get("team_id"):
        owned, bank = _my_squad(st["boot"], body["team_id"])
    elif body.get("squad"):
        owned, bank = [int(i) for i in body["squad"]], int(body.get("bank", 0))
    else:
        return jsonify({"error": "Give team_id or squad"}), 400
    players = {p["id"]: p for p in _players(st)}
    gw, gws = st["gws"][0], st["gws"]
    xp = lambda i, g=gw: players[i]["xpts"].get(g, 0.0)
    pos_of = {i: players[i]["pos"] for i in owned}
    xi = P.best_xi(owned, xp, pos_of) or []
    teams = {t["id"]: t["short_name"] for t in st["boot"]["teams"]}
    rows = []
    for i in owned:
        p = players[i]
        fx = st["model"][i]["fixtures"]
        nxt = [{"opp": teams[v["opp"]], "home": v["home"], "p": st["cal"]["probs"].get(fid, {}).get(gw, 0),
                "xpts": v["xpts"], "components": v["components"]}
               for fid, v in fx.items() if st["cal"]["probs"].get(fid, {}).get(gw)]
        alerts = []
        for g in gws:
            c = st["cal"]["teams"].get(p["team"], {}).get(g, {})
            if c.get("p_blank", 0) >= 0.05:
                alerts.append({"gw": g, "kind": "blank", "p": c["p_blank"]})
            if c.get("p_double", 0) >= 0.05:
                alerts.append({"gw": g, "kind": "double", "p": c["p_double"]})
        rows.append({**{k: p[k] for k in ("id", "name", "pos", "team_name", "price", "status", "chance", "news",
                                            "ownership", "form", "minutes")},
                     "xpts_next": round(xp(i), 2), "xpts_6": round(sum(xp(i, g) for g in gws), 2),
                     "xpts": p["xpts"], "xi": i in xi, "next": nxt, "alerts": alerts})
    captains = sorted((r for r in rows if r["xi"]), key=lambda r: -r["xpts_next"])
    cap = captains[0]["id"] if captains else None
    for r in rows:
        r["captain"] = r["id"] == cap
    order = {"GKP": 0, "DEF": 1, "MID": 2, "FWD": 3}
    rows.sort(key=lambda r: (not r["xi"], order[r["pos"]], -r["xpts_next"]))
    total = sum(r["xpts_next"] for r in rows if r["xi"]) + (captains[0]["xpts_next"] if captains else 0)
    return jsonify({"gw": gw, "gws": gws, "bank": bank, "players": rows, "xi_xpts": round(total, 2),
                    "captains": [{"id": r["id"], "name": r["name"], "xpts": r["xpts_next"]} for r in captains[:5]],
                    "bench_xpts": round(sum(r["xpts_next"] for r in rows if not r["xi"]), 2),
                    "feed": st["cal"]["feed"]})


# ── Model check (replay of past gameweeks) ───────────────────────────────────

REPLAY_FILE = os.path.join(S.DATA_DIR, "replay_report.json")


@bp.get("/replay")
def replay_get():
    if not os.path.exists(REPLAY_FILE):
        return jsonify({"summary": None})
    with open(REPLAY_FILE) as fh:
        return jsonify(json.load(fh))


@bp.post("/replay")
def replay_run():
    import replay as R
    body = request.get_json(force=True) or {}
    boot, fixtures = C.bootstrap(), C.fixtures()
    last = C.last_finished_gw(boot)
    gw_from = int(body.get("from") or max(2, last - 9))
    rep = R.replay(boot, fixtures, C.histories(boot), gw_from, last, with_old=bool(body.get("with_old", True)))
    rep["run_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    os.makedirs(os.path.dirname(REPLAY_FILE), exist_ok=True)
    with open(REPLAY_FILE, "w") as fh:
        json.dump(rep, fh)
    return jsonify(rep)
