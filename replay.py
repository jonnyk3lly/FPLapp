"""Replay past gameweeks: predict each one using only data from before it,
then score the predictions against the points players actually scored.

    python replay.py                    # live FPL data, GW 6 to last finished
    python replay.py --from 8 --to 15
    python replay.py --sample           # synthetic season (no network)

Compared, per gameweek, over players who played in the previous 6 matches:
    new xPts          maths.build_model(before_round=t)
    old composite     app.enrich() composite score (0-100)
    old projection    app.project_gw_points()
    form              mean points over the player's last 4 matches

Reports Pearson r, Spearman rho, and the mean actual points of each method's
top 30 picks. Fixture moves are not replayed: past fixtures use the gameweek
they were finally played in.
Writes data/replay_report.json.
"""
import argparse
import json
import os
import statistics
import sys
from collections import defaultdict

from fplcore import maths as M
from fplcore import settings as S

POS_ID = {"GKP": 1, "DEF": 2, "MID": 3, "FWD": 4}


def pearson(a, b):
    if len(a) < 3 or statistics.pstdev(a) == 0 or statistics.pstdev(b) == 0:
        return None
    return statistics.correlation(a, b)


def spearman(a, b):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    return pearson(ranks(a), ranks(b))


def top_n_actual(pred, actual, n=30):
    idx = sorted(range(len(pred)), key=lambda i: -pred[i])[:n]
    return statistics.mean(actual[i] for i in idx) if idx else None


# ── Old model, rebuilt from history so it sees only data before round t ──────

def _pseudo_raw(e, rows):
    tot = lambda k: sum(float(r.get(k) or 0) for r in rows)
    mins = tot("minutes")
    per90 = lambda k: f"{(tot(k) / mins * 90) if mins else 0:.2f}"
    last4 = rows[-4:]
    return {**e, "form": f"{(sum(r.get('total_points', 0) for r in last4) / len(last4)) if last4 else 0:.1f}",
            "total_points": int(tot("total_points")), "minutes": int(mins), "starts": int(tot("starts")),
            "goals_scored": int(tot("goals_scored")), "assists": int(tot("assists")),
            "goals_conceded": int(tot("goals_conceded")), "bps": int(tot("bps")), "bonus": int(tot("bonus")),
            "defensive_contribution": int(tot("defensive_contribution")),
            "expected_goals": f"{tot('expected_goals'):.2f}", "expected_assists": f"{tot('expected_assists'):.2f}",
            "expected_goal_involvements": f"{tot('expected_goals') + tot('expected_assists'):.2f}",
            "expected_goals_conceded": f"{tot('expected_goals_conceded'):.2f}",
            "expected_goals_per_90": per90("expected_goals"), "expected_assists_per_90": per90("expected_assists"),
            "expected_goal_involvements_per_90": f"{((tot('expected_goals') + tot('expected_assists')) / mins * 90) if mins else 0:.2f}",
            "expected_goals_conceded_per_90": per90("expected_goals_conceded"),
            "status": "a", "chance_of_playing_next_round": None, "chance_of_playing_this_round": None,
            "transfers_in_event": 0, "transfers_out_event": 0, "cost_change_event": 0}


def old_model(bootstrap, fixtures, histories, t):
    try:
        main = sys.modules.get("__main__")
        old = sys.modules.get("app") or (main if hasattr(main, "enrich") else None)
        if old is None:
            import app as old
    except Exception as e:                     # old app not importable: skip the comparison
        print("old model skipped:", e, file=sys.stderr)
        return None
    teams = {tm["id"]: tm for tm in bootstrap["teams"]}
    raw = {}
    for e in bootstrap["elements"]:
        rows = [r for r in histories.get(e["id"], []) if r.get("round", 0) < t]
        raw[e["id"]] = _pseudo_raw(e, rows)
    fx = [f for f in fixtures if f.get("event")]
    for f in fx:
        f.setdefault("team_h_difficulty", 3)
        f.setdefault("team_a_difficulty", 3)
    fix_map = old.build_fix_map(fx, teams, t)
    dgw = old.get_dgw_map(fix_map, t)
    stats = old.build_team_stats(raw)
    out = {}
    for pid, p in raw.items():
        try:
            en = old.enrich(p, teams, fix_map, dgw, stats)
            out[pid] = {"composite": en["composite"], "proj": old.project_gw_points(en, t)["proj"]}
        except Exception:
            continue
    return out


# ── Replay ───────────────────────────────────────────────────────────────────

def replay(bootstrap, fixtures, histories, gw_from, gw_to, with_old=True):
    elements = bootstrap["elements"]
    actual = defaultdict(lambda: defaultdict(float))
    for pid, rows in histories.items():
        for r in rows:
            actual[r["round"]][pid] += r.get("total_points", 0)

    report = []
    for t in range(gw_from, gw_to + 1):
        probs = {f["id"]: {f["event"]: 1.0} for f in fixtures if f.get("event")}
        fx_t = [{**f, "finished": bool(f.get("event") and f["event"] < t)} for f in fixtures]
        model, _ = M.build_model(elements, histories, fx_t, probs, [t], before_round=t)
        old = old_model(bootstrap, [dict(f) for f in fixtures], histories, t) if with_old else None

        pids, cols = [], defaultdict(list)
        for e in elements:
            pid = e["id"]
            prior = [r for r in histories.get(pid, []) if r.get("round", 0) < t][-S.N_RECENT_MATCHES:]
            if not any((r.get("minutes") or 0) > 0 for r in prior):
                continue
            pids.append(pid)
            cols["actual"].append(actual[t].get(pid, 0.0))
            cols["new xPts"].append(model[pid]["xpts"][t])
            last4 = prior[-4:]
            cols["form"].append(sum(r.get("total_points", 0) for r in last4) / len(last4))
            if old is not None:
                o = old.get(pid, {"composite": 0, "proj": 0})
                cols["old composite"].append(o["composite"])
                cols["old projection"].append(o["proj"])
        row = {"gw": t, "players": len(pids)}
        for name, vals in cols.items():
            if name == "actual":
                continue
            row[name] = {"pearson": pearson(vals, cols["actual"]), "spearman": spearman(vals, cols["actual"]),
                         "top30_actual": top_n_actual(vals, cols["actual"])}
        report.append(row)

    methods = [k for k in report[0] if k not in ("gw", "players")] if report else []
    summary = {}
    for m in methods:
        vals = lambda key: [r[m][key] for r in report if r[m][key] is not None]
        summary[m] = {k: (round(statistics.mean(vals(k)), 4) if vals(k) else None)
                      for k in ("pearson", "spearman", "top30_actual")}
    return {"from": gw_from, "to": gw_to, "summary": summary, "by_gw": report}


def print_report(rep):
    print(f"Replay GW{rep['from']}-GW{rep['to']}  (mean over gameweeks)")
    print(f"{'method':<16}{'pearson':>10}{'spearman':>10}{'top-30 actual pts':>20}")
    for m, s in sorted(rep["summary"].items(), key=lambda kv: -(kv[1]["pearson"] or -9)):
        fmt = lambda v: f"{v:.3f}" if v is not None else "-"
        print(f"{m:<16}{fmt(s['pearson']):>10}{fmt(s['spearman']):>10}{fmt(s['top30_actual']):>20}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="gw_from", type=int, default=6)
    ap.add_argument("--to", dest="gw_to", type=int, default=None)
    ap.add_argument("--sample", action="store_true", help="synthetic season, no network")
    ap.add_argument("--no-old", action="store_true", help="skip the old-model comparison")
    a = ap.parse_args()
    if a.sample:
        from tests.sample_data import make_season
        d = make_season()
        boot, fixtures, hist = d["bootstrap"], d["fixtures"], d["histories"]
    else:
        from fplcore import fpl_client as C
        boot, fixtures = C.bootstrap(), C.fixtures()
        hist = C.histories(boot)
    last = max((e["id"] for e in boot["events"] if e.get("finished")), default=0)
    gw_to = min(a.gw_to or last, last)
    rep = replay(boot, fixtures, hist, a.gw_from, gw_to, with_old=not a.no_old)
    print_report(rep)
    os.makedirs(S.DATA_DIR, exist_ok=True)
    with open(os.path.join(S.DATA_DIR, "replay_report.json"), "w") as fh:
        json.dump(rep, fh, indent=1)


if __name__ == "__main__":
    main()
