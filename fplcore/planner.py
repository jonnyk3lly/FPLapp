"""Season planner: a gameweek-by-gameweek board from the next GW to GW38.

For the first `plan_horizon` GWs the optimiser plans moves (or only the moves
the user pencilled in); after that the last planned squad is carried forward
and only its XI and captain are picked each week. Every fixture carries the
chance it is played in that GW, from fixtures.py.
"""
from itertools import product

from . import fixtures as FX
from . import maths as M
from . import optimiser as O
from .scoring import XI_LIMITS

LAST_GW = 38


def best_xi(squad, xp, pos_of):
    """Highest-xPts legal XI from a 15-man squad (exhaustive over formations)."""
    by = {p: sorted((i for i in squad if pos_of[i] == p), key=lambda i: -xp(i)) for p in ("GKP", "DEF", "MID", "FWD")}
    best, best_v = None, -1.0
    for d, m, f in product(range(3, 6), range(2, 6), range(1, 4)):
        if d + m + f != 10 or len(by["DEF"]) < d or len(by["MID"]) < m or len(by["FWD"]) < f or not by["GKP"]:
            continue
        xi = by["GKP"][:1] + by["DEF"][:d] + by["MID"][:m] + by["FWD"][:f]
        v = sum(xp(i) for i in xi)
        if v > best_v:
            best, best_v = xi, v
    return best


def _fixture_cells(team, gw, cal, fixtures_by_id, short):
    out = []
    for fid, by_gw in cal["probs"].items():
        p = by_gw.get(gw)
        if not p:
            continue
        f = fixtures_by_id[fid]
        if team not in (f["team_h"], f["team_a"]):
            continue
        home = f["team_h"] == team
        opp = f["team_a"] if home else f["team_h"]
        out.append({"fixture": fid, "opp": short[opp], "home": home, "p": round(p, 3)})
    return sorted(out, key=lambda c: -c["p"])


def _state(cells):
    if not cells:
        return "blank"
    if any(c["p"] < 0.999 for c in cells):
        return "risk"
    return "double" if len(cells) >= 2 else "ok"


def build_board(bootstrap, fixtures, histories, ext, owned, bank=0, free_transfers=1,
                plan_horizon=6, plan=None, current_gw=None):
    """plan: {"moves": {gw: {"in": [ids], "out": [ids]}}, "auto": bool,
              "bench_boost_gw", "triple_captain_gw", "wildcard_gw", "free_hit_gw", "max_hits"}
    auto=True lets the optimiser add moves around the pencilled ones;
    auto=False makes only the pencilled moves."""
    plan = plan or {}
    gw0 = current_gw or next((e["id"] for e in bootstrap["events"] if e.get("is_next")), None) \
        or next((e["id"] for e in bootstrap["events"] if e.get("is_current")), 1)
    gws = list(range(gw0, LAST_GW + 1))
    cal = FX.build_calendar(bootstrap, fixtures, ext, gw0)
    model, _ = M.build_model(bootstrap["elements"], histories, fixtures, cal["probs"], gws)
    teams = {t["id"]: t for t in bootstrap["teams"]}
    short = {tid: t["short_name"] for tid, t in teams.items()}
    els = {e["id"]: e for e in bootstrap["elements"]}
    players = [{"id": e["id"], "name": e["web_name"], "pos": model[e["id"]]["pos"], "team": e["team"],
                "price": e["now_cost"], "xpts": model[e["id"]]["xpts"]} for e in bootstrap["elements"]]
    by_id = {p["id"]: p for p in players}
    pos_of = {p["id"]: p["pos"] for p in players}

    opts = {"mode": "transfers", "horizon": min(plan_horizon, len(gws)), "bank": bank,
            "free_transfers": free_transfers, "forced_moves": plan.get("moves") or {},
            "only_forced": not plan.get("auto", True), "max_hits": plan.get("max_hits")}
    for k in ("bench_boost_gw", "triple_captain_gw", "wildcard_gw", "free_hit_gw"):
        if plan.get(k):
            opts[k] = int(plan[k])
    res = O.optimise(players, gws, owned=owned, opts=opts)["options"][0]
    steps = {st["gw"]: st for st in res["plan"]}

    fixtures_by_id = {f["id"]: f for f in fixtures}
    board, squad = [], list(owned)
    for g in gws:
        st = steps.get(g)
        if st:
            squad, playing = st["squad"], st["playing"]
            xi, cap = st["xi"], st["captain"]
        else:
            playing = squad
            xp = lambda i, g=g: by_id[i]["xpts"].get(g, 0.0)
            xi = best_xi(playing, xp, pos_of)
            cap = max(xi, key=xp)
        bought = set(st["in"]) if st else set()
        rows = []
        for i in playing:
            cells = _fixture_cells(by_id[i]["team"], g, cal, fixtures_by_id, short)
            e = els[i]
            rows.append({"id": i, "name": e["web_name"], "pos": pos_of[i], "team": short[e["team"]],
                         "xpts": round(by_id[i]["xpts"].get(g, 0.0), 2), "xi": i in xi, "captain": i == cap,
                         "bought": i in bought, "fixtures": cells, "state": _state(cells),
                         "chance": e.get("chance_of_playing_next_round") if g == gw0 else None})
        rows.sort(key=lambda r: (not r["xi"], "GDMF".index(r["pos"][0]), -r["xpts"]))
        warnings = [f"{r['name']} {r['chance']}% to play" for r in rows
                    if r["xi"] and r["chance"] is not None and r["chance"] < 75]
        xi_x = sum(by_id[i]["xpts"].get(g, 0.0) for i in xi)
        cap_x = by_id[cap]["xpts"].get(g, 0.0) * (2 if st and st.get("chip") == "triple_captain" else 1)
        bench_x = sum(by_id[i]["xpts"].get(g, 0.0) for i in playing if i not in xi)
        board.append({
            "gw": g, "deadline": next((e["deadline_time"] for e in bootstrap["events"] if e["id"] == g), None),
            "planned": bool(st), "chip": st.get("chip") if st else None,
            "in": [{"id": i, "name": els[i]["web_name"]} for i in (st["in"] if st else [])],
            "out": [{"id": i, "name": els[i]["web_name"]} for i in (st["out"] if st else [])],
            "free_transfers": st["free_transfers"] if st else None, "hits": st["hits"] if st else 0,
            "bank": st["bank"] if st else None, "captain": els[cap]["web_name"],
            "xi_xpts": round(xi_x + cap_x + (bench_x if st and st.get("chip") == "bench_boost" else 0), 2),
            "players": rows, "warnings": warnings,
            "counts": {s: sum(1 for r in rows if r["state"] == s) for s in ("double", "blank", "risk")},
        })

    moves = []
    for m in cal["moves"]:
        f = fixtures_by_id[m["fixture"]]
        moves.append({**m, "home": short[f["team_h"]], "away": short[f["team_a"]]})
    return {"gw": gw0, "plan_horizon": opts["horizon"], "value": res["value"], "feed": cal["feed"],
            "board": board, "moves": moves,
            "settings": {k: opts.get(k) for k in ("bench_boost_gw", "triple_captain_gw", "wildcard_gw",
                                                  "free_hit_gw", "only_forced", "max_hits")}}
