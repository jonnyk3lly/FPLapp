"""Synthetic season in the exact shape of the FPL API, for tests and replays
when the real API cannot be reached.

make_season() simulates 20 clubs and ~500 players through the finished
gameweeks, then returns:
    bootstrap  {"events", "teams", "elements"}      like /bootstrap-static/
    fixtures   [...]                                like /fixtures/
    histories  {player_id: [rows]}                  like /element-summary/{id}/ "history"
    ext        {"matches", "rounds", ...}           like data/fixtures_ext.json
"""
import random
from datetime import datetime, timedelta, timezone
from math import exp

from fplcore.scoring import SCORING

TEAM_NAMES = ["Arsenal", "Aston Villa", "Bournemouth", "Brentford", "Brighton", "Burnley", "Chelsea",
              "Crystal Palace", "Everton", "Fulham", "Leeds", "Liverpool", "Man City", "Man Utd",
              "Newcastle", "Nott'm Forest", "Spurs", "Sunderland", "West Ham", "Wolves"]
SHORT = {"Arsenal": "ARS", "Aston Villa": "AVL", "Bournemouth": "BOU", "Brentford": "BRE", "Brighton": "BHA",
         "Burnley": "BUR", "Chelsea": "CHE", "Crystal Palace": "CRY", "Everton": "EVE", "Fulham": "FUL",
         "Leeds": "LEE", "Liverpool": "LIV", "Man City": "MCI", "Man Utd": "MUN", "Newcastle": "NEW",
         "Nott'm Forest": "NFO", "Spurs": "TOT", "Sunderland": "SUN", "West Ham": "WHU", "Wolves": "WOL"}
SHAPE = [("GKP", 2), ("DEF", 8), ("MID", 9), ("FWD", 6)]
START = datetime(2026, 8, 14, 17, 30, tzinfo=timezone.utc)


def _pois(rng, lam):
    L, k, p = exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


def round_robin(n):
    teams = list(range(1, n + 1))
    rounds = []
    for r in range(n - 1):
        pairs = []
        for i in range(n // 2):
            a, b = teams[i], teams[n - 1 - i]
            pairs.append((a, b) if r % 2 == 0 else (b, a))
        rounds.append(pairs)
        teams = [teams[0]] + [teams[-1]] + teams[1:-1]
    return rounds + [[(b, a) for a, b in rnd] for rnd in rounds]


def _points(pos, row):
    s = SCORING
    pts = 0
    if row["minutes"] > 0:
        pts += s["appearance_any"] + (s["appearance_60"] if row["minutes"] >= 60 else 0)
    pts += row["goals_scored"] * s["goal"][pos] + row["assists"] * s["assist"]
    if row["minutes"] >= 60 and row["goals_conceded"] == 0:
        pts += s["clean_sheet"][pos]
    pts += (row["goals_conceded"] // 2) * s["conceded_per_2"][pos]
    pts += (row["saves"] // 3) * s["saves_per_3"][pos]
    thr = s["defcon_threshold"][pos]
    if thr and row["defensive_contribution"] >= thr:
        pts += s["defcon_points"]
    return pts + row["bonus"]


def make_season(seed=7, finished_gws=14, postponed=True):
    rng = random.Random(seed)
    nT = len(TEAM_NAMES)
    att = {t: exp(rng.gauss(0, 0.25)) for t in range(1, nT + 1)}
    dfn = {t: exp(rng.gauss(0, 0.22)) for t in range(1, nT + 1)}
    teams = []
    for t, name in enumerate(TEAM_NAMES, 1):
        q = att[t] / dfn[t]
        sr = int(1000 + 300 * min(max((q - 0.6) / 1.0, 0), 1))
        teams.append({"id": t, "name": name, "short_name": SHORT[name], "code": t,
                      "strength": 2 + round(2 * min(max((q - 0.6) / 1.0, 0), 1)),
                      "strength_overall_home": sr + 20, "strength_overall_away": sr - 20})

    events = []
    for g in range(1, 39):
        dl = START + timedelta(days=7 * (g - 1))
        events.append({"id": g, "deadline_time": dl.isoformat().replace("+00:00", "Z"),
                       "finished": g <= finished_gws, "is_current": g == finished_gws,
                       "is_next": g == finished_gws + 1})

    # players
    players, pid = [], 1
    for t in range(1, nT + 1):
        for pos, n in SHAPE:
            for j in range(n):
                starter = j < {"GKP": 1, "DEF": 4, "MID": 4, "FWD": 2}[pos]
                p_start = (0.92 if starter else 0.18) * rng.uniform(0.85, 1.0)
                share_g = {"GKP": 0.0, "DEF": 0.03, "MID": 0.09, "FWD": 0.22}[pos] * rng.uniform(0.4, 1.6)
                share_a = {"GKP": 0.005, "DEF": 0.05, "MID": 0.10, "FWD": 0.08}[pos] * rng.uniform(0.4, 1.6)
                dc_rate = {"GKP": 0.0, "DEF": 9.5, "MID": 8.0, "FWD": 3.0}[pos] * rng.uniform(0.6, 1.4)
                players.append({"id": pid, "team": t, "pos": pos, "p_start": p_start, "sg": share_g,
                                "sa": share_a, "dc": dc_rate, "name": f"{SHORT[TEAM_NAMES[t-1]]}-{pos[0]}{j+1}"})
                pid += 1

    sched = round_robin(nT)
    fixtures, fid = [], 1
    for g, pairs in enumerate(sched, 1):
        ko = START + timedelta(days=7 * (g - 1) + 1, hours=-2.5)
        for h, a in pairs:
            fixtures.append({"id": fid, "event": g, "team_h": h, "team_a": a,
                             "kickoff_time": ko.isoformat().replace("+00:00", "Z"),
                             "finished": g <= finished_gws, "team_h_score": None, "team_a_score": None,
                             "team_h_difficulty": 3, "team_a_difficulty": 3})
            fid += 1
    if postponed:
        # one fixture already pulled out of its GW by the league
        f = next(f for f in fixtures if f["event"] == finished_gws + 3)
        f["event"], f["kickoff_time"] = None, None

    histories = {p["id"]: [] for p in players}
    by_team = {}
    for p in players:
        by_team.setdefault(p["team"], []).append(p)

    for f in fixtures:
        if not f["finished"]:
            continue
        xg_h = 1.35 * att[f["team_h"]] * dfn[f["team_a"]] * 1.1
        xg_a = 1.35 * att[f["team_a"]] * dfn[f["team_h"]] * 0.9
        gh, ga = _pois(rng, xg_h), _pois(rng, xg_a)
        f["team_h_score"], f["team_a_score"] = gh, ga
        for team, opp, xg, goals, xgc, conc, home in ((f["team_h"], f["team_a"], xg_h, gh, xg_a, ga, True),
                                                      (f["team_a"], f["team_h"], xg_a, ga, xg_h, gh, False)):
            squad = by_team[team]
            mins = {}
            for pos, n in SHAPE:
                need = {"GKP": 1, "DEF": 4, "MID": 4, "FWD": 2}[pos]
                group = sorted((p for p in squad if p["pos"] == pos), key=lambda p: -p["p_start"] * rng.random())
                for k, p in enumerate(group):
                    if k < need:
                        mins[p["id"]] = 90 if pos == "GKP" else rng.choice([90, 90, 90, 75, 65, 58])
                    elif pos != "GKP" and rng.random() < 0.25:
                        mins[p["id"]] = rng.randint(5, 32)
                    else:
                        mins[p["id"]] = 0
            on = [p for p in squad if mins[p["id"]] > 0]
            wg = [p["sg"] * mins[p["id"]] / 90 for p in on]
            wa = [p["sa"] * mins[p["id"]] / 90 for p in on]
            tg, ta = sum(wg) or 1, sum(wa) or 1
            scorers = rng.choices(on, weights=wg, k=goals) if goals and sum(wg) else []
            assisters = [rng.choices(on, weights=wa)[0] for _ in scorers if rng.random() < 0.75]
            rows = {}
            for p in squad:
                m = mins[p["id"]]
                r = {"round": f["event"], "fixture": f["id"], "opponent_team": opp, "was_home": home,
                     "kickoff_time": f["kickoff_time"], "minutes": m, "starts": int(m >= 45),
                     "goals_scored": sum(1 for s in scorers if s is p),
                     "assists": sum(1 for s in assisters if s is p),
                     "expected_goals": round(xg * (p["sg"] * m / 90) / tg, 3) if m else 0.0,
                     "expected_assists": round(xg * 0.75 * (p["sa"] * m / 90) / ta, 3) if m else 0.0,
                     "expected_goals_conceded": round(xgc * m / 90, 2),
                     "goals_conceded": conc if m >= 60 else (round(conc * m / 90) if m else 0),
                     "saves": (_pois(rng, 3.2 * xgc) if p["pos"] == "GKP" and m else 0),
                     "defensive_contribution": _pois(rng, p["dc"] * m / 90) if m else 0,
                     "bonus": 0, "bps": 0}
                rows[p["id"]] = r
            for r in rows.values():
                r["expected_goal_involvements"] = round(r["expected_goals"] + r["expected_assists"], 2)
            ranked = sorted((p for p in squad if mins[p["id"]]), key=lambda p: -_points(p["pos"], rows[p["id"]]))
            for b, p in zip((3, 2, 1), ranked[:3] if rng.random() < 0.5 else ranked[:1]):
                rows[p["id"]]["bonus"] = b
            for p in squad:
                rows[p["id"]]["total_points"] = _points(p["pos"], rows[p["id"]])
                histories[p["id"]].append(rows[p["id"]])

    elements = []
    for p in players:
        h = histories[p["id"]]
        tot = lambda k: sum(r[k] for r in h)
        pts = tot("total_points")
        price = {"GKP": 45, "DEF": 45, "MID": 50, "FWD": 55}[p["pos"]] + int(min(pts, 120) / 120 * 70) // 5 * 5
        status, chance = "a", None
        roll = rng.random()
        if roll < 0.03:
            status, chance = "i", 0
        elif roll < 0.06:
            status, chance = "d", 75
        mins = tot("minutes")
        elements.append({
            "id": p["id"], "web_name": p["name"], "first_name": p["name"], "second_name": "",
            "team": p["team"], "team_code": p["team"], "code": p["id"],
            "element_type": {"GKP": 1, "DEF": 2, "MID": 3, "FWD": 4}[p["pos"]],
            "now_cost": price, "total_points": pts, "status": status,
            "chance_of_playing_next_round": chance, "chance_of_playing_this_round": chance, "news": "",
            "minutes": mins, "starts": tot("starts"), "goals_scored": tot("goals_scored"),
            "assists": tot("assists"), "clean_sheets": 0, "goals_conceded": tot("goals_conceded"),
            "saves": tot("saves"), "bonus": tot("bonus"), "bps": 0,
            "defensive_contribution": tot("defensive_contribution"),
            "expected_goals": f"{sum(r['expected_goals'] for r in h):.2f}",
            "expected_assists": f"{sum(r['expected_assists'] for r in h):.2f}",
            "expected_goal_involvements": f"{sum(r['expected_goal_involvements'] for r in h):.2f}",
            "expected_goals_conceded": f"{sum(r['expected_goals_conceded'] for r in h):.2f}",
            "expected_goals_per_90": f"{(sum(r['expected_goals'] for r in h) / mins * 90) if mins else 0:.2f}",
            "expected_assists_per_90": f"{(sum(r['expected_assists'] for r in h) / mins * 90) if mins else 0:.2f}",
            "expected_goal_involvements_per_90": f"{(sum(r['expected_goal_involvements'] for r in h) / mins * 90) if mins else 0:.2f}",
            "expected_goals_conceded_per_90": f"{(sum(r['expected_goals_conceded'] for r in h) / mins * 90) if mins else 0:.2f}",
            "form": f"{(sum(r['total_points'] for r in h[-4:]) / 4) if h else 0:.1f}",
            "selected_by_percent": f"{rng.uniform(0.1, 40):.1f}",
            "transfers_in_event": 0, "transfers_out_event": 0, "cost_change_event": 0,
        })

    # external feed: EFL Cup QF played, SF drawn, final undrawn on a PL weekend;
    # FA Cup R3 drawn, QF undrawn on a PL weekend.
    ko = lambda g, dh=0: (START + timedelta(days=7 * (g - 1) + 1 + dh, hours=-2.5)).isoformat().replace("+00:00", "Z")
    ext = {"fetched_at": "2026-12-08T06:00:00+00:00", "source": "sample", "season": 2026,
           "matches": [
               {"competition": "EFL Cup", "round": "Quarter-finals", "round_index": 4, "date": ko(finished_gws, 3),
                "home": "Arsenal", "away": "Wolves", "status": "FT", "winner": "home"},
               {"competition": "EFL Cup", "round": "Quarter-finals", "round_index": 4, "date": ko(finished_gws, 3),
                "home": "Newcastle", "away": "Leeds", "status": "FT", "winner": "away"},
               {"competition": "EFL Cup", "round": "Semi-finals", "round_index": 5, "date": ko(finished_gws + 5, 3),
                "home": "Arsenal", "away": "Leeds", "status": "NS", "winner": None},
               {"competition": "FA Cup", "round": "3rd Round", "round_index": 2, "date": ko(finished_gws + 7, 1),
                "home": "Man City", "away": "Stockport County", "status": "NS", "winner": None},
               {"competition": "UCL", "round": "League Stage - 7", "round_index": 6, "date": ko(finished_gws + 7, 3),
                "home": "Liverpool", "away": "Inter", "status": "NS", "winner": None},
           ],
           "rounds": [
               {"competition": "EFL Cup", "round": "Final", "round_index": 6, "date": ko(finished_gws + 14, 1)},
               {"competition": "FA Cup", "round": "Quarter-finals", "round_index": 5, "date": ko(finished_gws + 16, 0)},
           ]}
    return {"bootstrap": {"events": events, "teams": teams, "elements": elements},
            "fixtures": fixtures, "histories": histories, "ext": ext, "truth": {"att": att, "dfn": dfn}}
