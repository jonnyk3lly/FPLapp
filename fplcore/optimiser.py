"""Squad optimiser: maximises squad value V (maths step 6) within FPL's rules.

One integer programme covers every mode:
    transfer_mode "single"   one squad for the whole horizon, picked freely
                             (Wildcard, Free Hit, Pre-season)
    transfer_mode "rolling"  start from the current squad; each GW may buy and
                             sell, with free transfers banked and 4 points per
                             extra move (weekly transfers)

Prices are in tenths of a million, as the FPL API sends them.
Solved with PuLP 2.9 and the CBC solver it ships with (pip install pulp==2.9.0);
HiGHS is used instead when highspy is installed.
"""
import pulp

from . import settings as S
from .scoring import SQUAD_SHAPE, XI_LIMITS, MAX_PER_CLUB, MAX_FREE_TRANSFERS, HIT_COST, POSITIONS

DEFAULTS = {
    "mode": "wildcard",
    "horizon": None,             # from the preset when None
    "transfer_mode": None,       # from the preset when None
    "discount": S.DISCOUNT,
    "bench_weight": S.BENCH_WEIGHT,
    "budget": None,              # tenths; default = squad selling value + bank, or 1000
    "bank": 0,                   # tenths, current money in the bank
    "leave_in_bank": 0,          # tenths kept back
    "free_transfers": None,      # rolling mode; from the preset when None
    "max_hits": None,            # rolling mode; None = no limit
    "locks": [],                 # player ids that must be in the squad (every GW)
    "bans": [],                  # player ids never picked
    "banned_teams": [],          # team ids never picked
    "max_per_club": MAX_PER_CLUB,
    "price_bands": [],           # [{"pos","min_price","max_price","min_count","max_count"}], prices in tenths
    "bench_boost_gw": None,
    "triple_captain_gw": None,
    "options": 1,                # up to 3 squads, each excluding the one before
    "pool_per_position": S.POOL_PER_POSITION,
    "time_limit": S.SOLVER_TIME_LIMIT,
}


class OptimiserError(ValueError):
    pass


def _solver(time_limit):
    if "HiGHS" in pulp.listSolvers(onlyAvailable=True):
        return pulp.getSolver("HiGHS", msg=False, timeLimit=time_limit)
    return pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit)


def _settings(opts):
    o = {**DEFAULTS, **{k: v for k, v in (opts or {}).items() if v is not None}}
    preset = S.PRESETS.get(o["mode"])
    if not preset:
        raise OptimiserError(f"Unknown mode {o['mode']!r}; use one of {', '.join(S.PRESETS)}")
    for k in ("horizon", "transfer_mode", "free_transfers"):
        if o.get(k) is None:
            o[k] = preset[k]
    o["options"] = max(1, min(3, int(o["options"])))
    return o


def _pool(players, gws, owned, o):
    """Keep the best `pool_per_position` per position by horizon xPts, plus
    every owned and locked player. Speed only: the rest cannot make the XI."""
    keep = set(owned) | set(o["locks"])
    banned = set(o["bans"])
    team_of = {p["id"]: p["team"] for p in players}
    clash = [i for i in o["locks"] if i in banned or team_of.get(i) in o["banned_teams"]]
    if clash:
        raise OptimiserError(f"Locked players {clash} are also banned (player or club)")
    missing = [i for i in o["locks"] if i not in team_of]
    if missing:
        raise OptimiserError(f"Locked players {missing} are not in the player list")
    by_pos = {p: [] for p in POSITIONS}
    for pl in players:
        if pl["id"] not in keep and (pl["id"] in banned or pl["team"] in o["banned_teams"]):
            continue
        by_pos[pl["pos"]].append(pl)
    out = []
    for pos, lst in by_pos.items():
        lst.sort(key=lambda p: -sum(p["xpts"].get(g, 0.0) for g in gws))
        chosen = {p["id"] for p in lst[: o["pool_per_position"]]} | keep
        out += [p for p in lst if p["id"] in chosen]
    return out


def optimise(players, gws, owned=None, sell_prices=None, opts=None):
    """players: [{"id","name","pos","team","price","xpts":{gw: x}}]
    gws: gameweeks from the next one onwards (the horizon is cut from this)
    owned: current squad ids (rolling mode, or to price a wildcard)
    sell_prices: {id: selling price in tenths} for owned players
    """
    o = _settings(opts)
    gws = list(gws)[: o["horizon"]]
    if not gws:
        raise OptimiserError("No gameweeks left in the horizon")
    owned = list(owned or [])
    sell = {pid: (sell_prices or {}).get(pid) for pid in owned}
    pool = _pool(players, gws, owned, o)
    by_id = {p["id"]: p for p in pool}
    for pid in owned:
        if pid not in by_id:
            raise OptimiserError(f"Owned player {pid} is not in the player list")
        if sell[pid] is None:
            sell[pid] = by_id[pid]["price"]
    rolling = o["transfer_mode"] == "rolling"
    if rolling and len(owned) != 15:
        raise OptimiserError("Transfers mode needs the current 15-man squad")
    if o["budget"] is None:
        o["budget"] = (sum(sell.values()) + o["bank"]) if owned else 1000

    results, cuts = [], []
    for _ in range(o["options"]):
        res = _solve(pool, by_id, gws, owned, sell, o, cuts, rolling)
        if res is None:
            if not results:
                raise OptimiserError("No valid squad: loosen the budget, locks, bans or price bands")
            break
        results.append(res)
        cuts.append(set(res["final_squad"]))
    return {"settings": {k: v for k, v in o.items() if k != "time_limit"}, "gws": gws, "options": results}


def _solve(pool, by_id, gws, owned, sell, o, cuts, rolling):
    ids = [p["id"] for p in pool]
    prob = pulp.LpProblem("fpl", pulp.LpMaximize)
    T = range(len(gws))

    if rolling:
        s = {(i, t): pulp.LpVariable(f"s_{i}_{t}", cat="Binary") for i in ids for t in T}
        buy = {(i, t): pulp.LpVariable(f"in_{i}_{t}", cat="Binary") for i in ids for t in T}
        sel = {(i, t): pulp.LpVariable(f"out_{i}_{t}", cat="Binary") for i in ids for t in T}
        ft = {t: pulp.LpVariable(f"ft_{t}", 0, MAX_FREE_TRANSFERS, cat="Integer") for t in T}
        hits = {t: pulp.LpVariable(f"hit_{t}", 0, None, cat="Integer") for t in T}
        bank = {t: pulp.LpVariable(f"bank_{t}", o["leave_in_bank"], None) for t in T}
    else:
        one = {i: pulp.LpVariable(f"s_{i}", cat="Binary") for i in ids}
        s = {(i, t): one[i] for i in ids for t in T}
    x = {(i, t): pulp.LpVariable(f"x_{i}_{t}", cat="Binary") for i in ids for t in T}
    c = {(i, t): pulp.LpVariable(f"c_{i}_{t}", cat="Binary") for i in ids for t in T}

    # ── Objective: V = sum_t delta^t (XI + captain + b * bench - 4 * hits) ──
    obj = []
    for t, g in enumerate(gws):
        w = o["discount"] ** t
        bw = 1.0 if o["bench_boost_gw"] == g else o["bench_weight"]
        cap_mult = 2.0 if o["triple_captain_gw"] == g else 1.0
        for i in ids:
            xp = by_id[i]["xpts"].get(g, 0.0)
            obj.append(w * xp * ((1 - bw) * x[i, t] + bw * s[i, t] + cap_mult * c[i, t]))
        if rolling:
            obj.append(-w * HIT_COST * hits[t])
    prob += pulp.lpSum(obj)

    # ── Squad rules, every GW ───────────────────────────────────────────────
    for t in T:
        for pos, n in SQUAD_SHAPE.items():
            prob += pulp.lpSum(s[i, t] for i in ids if by_id[i]["pos"] == pos) == n
        for team in {by_id[i]["team"] for i in ids}:
            prob += pulp.lpSum(s[i, t] for i in ids if by_id[i]["team"] == team) <= o["max_per_club"]
        for i in o["locks"]:
            if i in by_id:
                prob += s[i, t] == 1
        for band in o["price_bands"]:
            members = [i for i in ids if by_id[i]["pos"] == band.get("pos", by_id[i]["pos"])
                       and band.get("min_price", 0) <= by_id[i]["price"] <= band.get("max_price", 10 ** 6)]
            if band.get("min_count") is not None:
                prob += pulp.lpSum(s[i, t] for i in members) >= band["min_count"]
            if band.get("max_count") is not None:
                prob += pulp.lpSum(s[i, t] for i in members) <= band["max_count"]
        # XI and captain
        prob += pulp.lpSum(x[i, t] for i in ids) == 11
        for pos, (lo, hi) in XI_LIMITS.items():
            xs = pulp.lpSum(x[i, t] for i in ids if by_id[i]["pos"] == pos)
            prob += xs >= lo
            prob += xs <= hi
        prob += pulp.lpSum(c[i, t] for i in ids) == 1
        for i in ids:
            prob += x[i, t] <= s[i, t]
            prob += c[i, t] <= x[i, t]

    # ── Money and transfers ─────────────────────────────────────────────────
    cost = {i: (sell[i] if i in sell else by_id[i]["price"]) for i in ids}
    if rolling:
        owned_set = set(owned)
        for t in T:
            for i in ids:
                prev = (1 if i in owned_set else 0) if t == 0 else s[i, t - 1]
                prob += s[i, t] == prev + buy[i, t] - sel[i, t]
                prob += buy[i, t] + sel[i, t] <= 1
            prev_bank = o["bank"] if t == 0 else bank[t - 1]
            prob += bank[t] == prev_bank + pulp.lpSum(cost[i] * sel[i, t] for i in ids) \
                - pulp.lpSum(by_id[i]["price"] * buy[i, t] for i in ids)
            n_moves = pulp.lpSum(buy[i, t] for i in ids)
            prob += hits[t] >= n_moves - ft[t]
            if t == 0:
                prob += ft[t] == min(int(o["free_transfers"]), MAX_FREE_TRANSFERS)
            else:
                prob += ft[t] <= ft[t - 1] - pulp.lpSum(buy[i, t - 1] for i in ids) + hits[t - 1] + 1
                prob += ft[t] >= 1
        if o["max_hits"] is not None:
            prob += pulp.lpSum(hits[t] for t in T) <= o["max_hits"]
    else:
        prob += pulp.lpSum(cost[i] * s[i, 0] for i in ids) <= o["budget"] - o["leave_in_bank"]

    last = len(gws) - 1
    for cut in cuts:
        prob += pulp.lpSum(s[i, last] for i in cut if i in by_id) <= 14

    solver = _solver(o["time_limit"])
    prob.solve(solver)
    if pulp.LpStatus[prob.status] not in ("Optimal",):
        if pulp.LpStatus[prob.status] == "Not Solved" and pulp.value(prob.objective) is not None:
            pass  # time limit hit with a feasible answer: still report it
        else:
            return None

    def on(var):
        return (var.value() or 0) > 0.5

    plan = []
    prev = set(owned)
    for t, g in enumerate(gws):
        squad = [i for i in ids if on(s[i, t])]
        xi = [i for i in squad if on(x[i, t])]
        cap = next(i for i in xi if on(c[i, t]))
        xp = lambda i: by_id[i]["xpts"].get(g, 0.0)
        vice = max((i for i in xi if i != cap), key=xp)
        bench_gk = [i for i in squad if i not in xi and by_id[i]["pos"] == "GKP"]
        bench_out = sorted((i for i in squad if i not in xi and by_id[i]["pos"] != "GKP"), key=lambda i: -xp(i))
        bw = 1.0 if o["bench_boost_gw"] == g else o["bench_weight"]
        value = sum(xp(i) for i in xi) + xp(cap) * (2 if o["triple_captain_gw"] == g else 1) \
            + bw * sum(xp(i) for i in bench_gk + bench_out)
        step = {"gw": g, "squad": squad, "xi": xi, "bench": bench_gk + bench_out,
                "captain": cap, "vice": vice, "value": round(value, 2),
                "xi_xpts": round(sum(xp(i) for i in xi), 2)}
        if rolling:
            step.update({"in": [i for i in ids if on(buy[i, t])], "out": [i for i in ids if on(sel[i, t])],
                         "free_transfers": int(round(ft[t].value())), "hits": int(round(hits[t].value())),
                         "bank": int(round(bank[t].value()))})
        elif t == 0 and owned:
            step.update({"in": sorted(set(squad) - prev), "out": sorted(prev - set(squad))})
        if not rolling:
            step["cost"] = sum(cost[i] for i in squad)
            step["bank"] = o["budget"] - step["cost"]
        plan.append(step)
        prev = set(squad)

    hits_list = [p.get("hits", 0) for p in plan]
    total = sum(o["discount"] ** t * (p["value"] - HIT_COST * h) for t, (p, h) in enumerate(zip(plan, hits_list)))
    return {"value": round(total, 2), "status": pulp.LpStatus[prob.status],
            "final_squad": plan[-1]["squad"], "plan": plan}
