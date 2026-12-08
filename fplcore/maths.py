"""Expected points, one function per formula in the plan doc ("The maths").

Every input is a real FPL API field (element-summary history rows, bootstrap
player and team records, fixtures) or a probability from fixtures.py.

    1. minutes_model         P(plays), P(60+), E[mins]
    2. shrunk_rate           per-90 rates pulled towards the position average
    3. team_strengths        A_t, D_t, league average L, home/away factors
    4. xpts_fixture          expected points for one fixture, by component
    5. xpts_gameweek         sum over fixtures weighted by P(fixture in GW)
    6. squad_value           V_g and the discounted horizon value V
"""
from collections import defaultdict
from math import exp, factorial

from . import settings as S
from .scoring import SCORING, POSITIONS

POS_MAP = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
RATE_FIELDS = ("expected_goals", "expected_assists", "defensive_contribution", "saves", "bonus")


# ── Poisson helpers ──────────────────────────────────────────────────────────

def pois_pmf(k, lam):
    return exp(-lam) * lam ** k / factorial(k) if lam > 0 else (1.0 if k == 0 else 0.0)


def pois_tail(threshold, lam):
    """P(X >= threshold) for X ~ Poisson(lam)."""
    if threshold <= 0:
        return 1.0
    return max(0.0, 1.0 - sum(pois_pmf(k, lam) for k in range(threshold)))


def pois_floor_div(div, lam):
    """E[floor(X / div)] for X ~ Poisson(lam)."""
    return sum((k // div) * pois_pmf(k, lam) for k in range(S.POISSON_MAX + 1))


def _f(row, key):
    return float(row.get(key) or 0)


# ── 1. Minutes ───────────────────────────────────────────────────────────────

def minutes_model(history_rows, chance=None, n=S.N_RECENT_MATCHES):
    """From the player's element-summary history (one row per team match,
    0 minutes when he did not play). `chance` = chance_of_playing_next_round.

    Returns P(plays), P(60+), E[mins] and mins when he plays (for Poisson terms).
    """
    a = 1.0 if chance is None else max(0.0, min(1.0, chance / 100.0))
    rows = sorted(history_rows, key=lambda r: (r.get("round", 0), r.get("kickoff_time") or ""))[-n:]
    if not rows:
        return {"p_plays": 0.0, "p60": 0.0, "e_mins": 0.0, "mins_if_plays": 0.0, "a": a, "n": 0}
    m = len(rows)
    played = [r for r in rows if (r.get("minutes") or 0) > 0]
    p_plays = len(played) / m
    p60 = sum(1 for r in rows if (r.get("minutes") or 0) >= 60) / m
    e_mins = sum((r.get("minutes") or 0) for r in rows) / m
    mins_if_plays = e_mins / p_plays if p_plays > 0 else 0.0
    return {"p_plays": a * p_plays, "p60": a * p60, "e_mins": a * e_mins,
            "mins_if_plays": mins_if_plays, "a": a, "n": m}


# ── 2. Player rates ──────────────────────────────────────────────────────────

def shrunk_rate(total, minutes, prior_rate, k=S.SHRINK_K):
    """(season total + k * position average) / (minutes/90 + k)."""
    return (total + k * prior_rate) / (minutes / 90.0 + k)


def season_totals(history_rows, before_round=None):
    """Sum the rate fields and minutes over history rows (optionally only rows
    from rounds before `before_round`, for replays)."""
    tot = defaultdict(float)
    for r in history_rows:
        if before_round is not None and r.get("round", 0) >= before_round:
            continue
        tot["minutes"] += r.get("minutes") or 0
        for f in RATE_FIELDS:
            tot[f] += _f(r, f)
    return dict(tot)


def position_priors(players):
    """players: iterable of {"pos", "totals"}. Per-90 position averages of each
    rate field, over players with at least MIN_MINUTES_FOR_PRIOR minutes."""
    sums = {p: defaultdict(float) for p in POSITIONS}
    for pl in players:
        t = pl["totals"]
        if t.get("minutes", 0) < S.MIN_MINUTES_FOR_PRIOR:
            continue
        s = sums[pl["pos"]]
        s["n90"] += t["minutes"] / 90.0
        for f in RATE_FIELDS:
            s[f] += t.get(f, 0.0)
    return {p: {f: (s[f] / s["n90"] if s["n90"] else 0.0) for f in RATE_FIELDS} for p, s in sums.items()}


def player_rates(totals, pos, priors, k=S.SHRINK_K):
    mins = totals.get("minutes", 0.0)
    return {f: shrunk_rate(totals.get(f, 0.0), mins, priors[pos][f], k) for f in RATE_FIELDS}


# ── 3. Opponent adjustment (replaces FDR) ────────────────────────────────────

def team_strengths(players, finished_fixtures):
    """players: iterable of {"team", "pos", "totals"}; finished_fixtures: FPL
    fixture records that have been played (with team_h_score/team_a_score).

    Team xG = sum of its players' expected_goals.
    Team xGC = sum of its goalkeepers' expected_goals_conceded (one keeper on
    the pitch at a time, so this counts each chance once).
    """
    matches = defaultdict(int)
    home_goals = away_goals = n_fix = 0
    for f in finished_fixtures:
        matches[f["team_h"]] += 1
        matches[f["team_a"]] += 1
        home_goals += f.get("team_h_score") or 0
        away_goals += f.get("team_a_score") or 0
        n_fix += 1
    xg, xgc = defaultdict(float), defaultdict(float)
    for pl in players:
        xg[pl["team"]] += pl["totals"].get("expected_goals", 0.0)
        if pl["pos"] == "GKP":
            xgc[pl["team"]] += pl["totals"].get("expected_goals_conceded", 0.0)
    teams = set(matches) | set(xg)
    team_matches = sum(matches.values())
    L = (sum(xg.values()) / team_matches) if team_matches else 1.3
    A, D = {}, {}
    for t in teams:
        m = matches.get(t, 0)
        A[t] = (xg[t] / m) / L if m and L else 1.0
        D[t] = (xgc[t] / m) / L if m and L else 1.0
    if n_fix and (home_goals + away_goals):
        per_team = (home_goals + away_goals) / (2 * n_fix)
        h_home, h_away = (home_goals / n_fix) / per_team, (away_goals / n_fix) / per_team
    else:
        h_home = h_away = 1.0
    return {"A": A, "D": D, "L": L, "h_home": h_home, "h_away": h_away, "matches": dict(matches)}


def fixture_lambdas(team, opp, home, strengths):
    """Expected goals for and against `team` in one fixture."""
    A, D, L = strengths["A"], strengths["D"], strengths["L"]
    h_own = strengths["h_home"] if home else strengths["h_away"]
    h_opp = strengths["h_away"] if home else strengths["h_home"]
    lam_for = L * A.get(team, 1.0) * D.get(opp, 1.0) * h_own
    lam_against = L * A.get(opp, 1.0) * D.get(team, 1.0) * h_opp
    return lam_for, lam_against, D.get(opp, 1.0) * h_own


# ── 4. Expected points for one fixture ───────────────────────────────────────

def xpts_fixture(pos, mins, rates, lam_against, attack_mult):
    """Expected FPL points for one fixture, split by component.

    mins: output of minutes_model; rates: output of player_rates;
    lam_against: expected goals the player's team concedes;
    attack_mult: D_opp * home/away factor (scales the player's own xG and xA).
    """
    p_plays, p60, e_mins, m_play = mins["p_plays"], mins["p60"], mins["e_mins"], mins["mins_if_plays"]
    n90 = e_mins / 90.0
    c = {}
    c["appearance"] = p_plays * SCORING["appearance_any"] + p60 * SCORING["appearance_60"]
    c["goals"] = rates["expected_goals"] * n90 * attack_mult * SCORING["goal"][pos]
    c["assists"] = rates["expected_assists"] * n90 * attack_mult * SCORING["assist"]
    c["clean_sheet"] = p60 * exp(-lam_against) * SCORING["clean_sheet"][pos]
    c["conceded"] = p60 * pois_floor_div(2, lam_against) * SCORING["conceded_per_2"][pos]
    thr = SCORING["defcon_threshold"][pos]
    c["defcon"] = (p60 * pois_tail(thr, rates["defensive_contribution"] * m_play / 90.0) * SCORING["defcon_points"]
                   if thr else 0.0)
    c["saves"] = (p_plays * pois_floor_div(3, rates["saves"] * m_play / 90.0) * SCORING["saves_per_3"][pos]
                  if SCORING["saves_per_3"][pos] else 0.0)
    c["bonus"] = rates["bonus"] * n90
    c = {k: round(v, 4) for k, v in c.items()}
    return {"total": round(sum(c.values()), 3), "components": c}


# ── 5. Expected points for one gameweek ──────────────────────────────────────

def xpts_gameweek(fixture_xpts, fixture_probs, gw):
    """fixture_xpts: {fixture_id: xpts_fixture total}; fixture_probs:
    {fixture_id: {gw: P(played in gw)}} from fixtures.py."""
    return sum(x * fixture_probs.get(fid, {}).get(gw, 0.0) for fid, x in fixture_xpts.items())


# ── 6. Squad value ───────────────────────────────────────────────────────────

def squad_value_gw(xi_xpts, captain_xpts, bench_xpts, bench_weight=S.BENCH_WEIGHT, triple_captain=False):
    cap = captain_xpts * (2 if triple_captain else 1)
    return sum(xi_xpts) + cap + bench_weight * sum(bench_xpts)


def squad_value(values_by_gw, hits_by_gw=None, discount=S.DISCOUNT, hit_cost=4):
    hits_by_gw = hits_by_gw or [0] * len(values_by_gw)
    return sum(discount ** i * (v - hit_cost * h) for i, (v, h) in enumerate(zip(values_by_gw, hits_by_gw)))


# ── Putting it together ──────────────────────────────────────────────────────

def build_model(elements, histories, fixtures, fixture_probs, gws, before_round=None):
    """Expected points for every player in every gameweek in `gws`.

    elements: bootstrap "elements"; histories: {player_id: element-summary
    "history" rows}; fixtures: FPL fixtures (all); fixture_probs: from
    fixtures.py; before_round: only use data from earlier rounds (replays).

    Returns {player_id: {"pos", "team", "xpts": {gw: x}, "fixtures": {fid: {...}},
    "minutes": {...}, "rates": {...}}} plus the team strengths.
    """
    players = []
    for e in elements:
        rows = histories.get(e["id"], [])
        if before_round is not None:
            rows = [r for r in rows if r.get("round", 0) < before_round]
        tot = season_totals(rows)
        tot["expected_goals_conceded"] = sum(_f(r, "expected_goals_conceded") for r in rows)
        players.append({"id": e["id"], "pos": POS_MAP[e["element_type"]], "team": e["team"],
                        "totals": tot, "rows": rows, "element": e})
    priors = position_priors(players)
    finished = [f for f in fixtures if f.get("finished") and f.get("event")
                and (before_round is None or f["event"] < before_round)]
    strengths = team_strengths(players, finished)

    by_team = defaultdict(list)
    for f in fixtures:
        if f.get("finished"):
            continue
        if before_round is not None and f.get("event") is not None and f["event"] < before_round:
            continue
        by_team[f["team_h"]].append((f, True))
        by_team[f["team_a"]].append((f, False))

    out = {}
    for pl in players:
        e = pl["element"]
        chance = None if before_round is not None else e.get("chance_of_playing_next_round")
        if before_round is None and e.get("status") in ("u", "n") and chance is None:
            chance = 0
        mins = minutes_model(pl["rows"], chance)
        rates = player_rates(pl["totals"], pl["pos"], priors)
        fx = {}
        for f, home in by_team.get(pl["team"], []):
            opp = f["team_a"] if home else f["team_h"]
            lam_for, lam_against, mult = fixture_lambdas(pl["team"], opp, home, strengths)
            r = xpts_fixture(pl["pos"], mins, rates, lam_against, mult)
            fx[f["id"]] = {"opp": opp, "home": home, "xpts": r["total"], "components": r["components"],
                           "lam_for": round(lam_for, 3), "lam_against": round(lam_against, 3)}
        fix_x = {fid: v["xpts"] for fid, v in fx.items()}
        out[pl["id"]] = {"pos": pl["pos"], "team": pl["team"], "minutes": mins,
                         "rates": {k: round(v, 4) for k, v in rates.items()},
                         "fixtures": fx,
                         "xpts": {g: round(xpts_gameweek(fix_x, fixture_probs, g), 3) for g in gws}}
    return out, strengths
