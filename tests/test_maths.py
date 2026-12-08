"""One hand-worked example per formula in maths.py. Run: python -m pytest -q"""
from math import exp, factorial, isclose

from fplcore import maths as M
from fplcore.scoring import SCORING


def pmf(k, lam):
    return exp(-lam) * lam ** k / factorial(k)


# ── Poisson helpers ──────────────────────────────────────────────────────────

def test_poisson_tail_and_floor():
    assert isclose(M.pois_tail(1, 1.0), 1 - exp(-1), rel_tol=1e-9)
    assert M.pois_tail(0, 3.0) == 1.0
    want = sum((k // 2) * pmf(k, 1.0) for k in range(30))
    assert isclose(M.pois_floor_div(2, 1.0), want, rel_tol=1e-6)
    assert M.pois_floor_div(3, 0.0) == 0.0


# ── 1. Minutes ───────────────────────────────────────────────────────────────

def test_minutes_model_last_six_with_chance():
    rows = [{"round": r, "minutes": m} for r, m in enumerate([0, 0, 90, 90, 0, 75, 20, 90], 1)]
    out = M.minutes_model(rows, chance=75, n=6)          # uses rounds 3-8: 90,90,0,75,20,90
    assert isclose(out["p_plays"], 0.75 * 5 / 6)
    assert isclose(out["p60"], 0.75 * 4 / 6)
    assert isclose(out["e_mins"], 0.75 * 365 / 6)
    assert isclose(out["mins_if_plays"], 365 / 5)


def test_minutes_model_no_history_and_no_flag():
    assert M.minutes_model([], None)["p_plays"] == 0.0
    out = M.minutes_model([{"round": 1, "minutes": 90}], None)
    assert out["a"] == 1.0 and out["p60"] == 1.0


# ── 2. Player rates ──────────────────────────────────────────────────────────

def test_shrunk_rate():
    # 3 xG in 10 full matches, position average 0.2 per 90, k = 5:
    # (3 + 5 * 0.2) / (10 + 5) = 4 / 15
    assert isclose(M.shrunk_rate(3.0, 900, 0.2, k=5), 4 / 15)
    # no minutes: exactly the position average
    assert isclose(M.shrunk_rate(0.0, 0, 0.2, k=5), 0.2)


def test_position_priors_skip_low_minutes():
    players = [{"pos": "FWD", "totals": {"minutes": 900, "expected_goals": 5.0}},
               {"pos": "FWD", "totals": {"minutes": 45, "expected_goals": 3.0}}]
    pri = M.position_priors(players)
    assert isclose(pri["FWD"]["expected_goals"], 0.5)


# ── 3. Opponent adjustment ───────────────────────────────────────────────────

def test_team_strengths_hand_example():
    # Two clubs, two matches each. Team 1 xG 4.0, team 2 xG 2.0 -> L = 6/4 = 1.5
    players = [
        {"team": 1, "pos": "FWD", "totals": {"expected_goals": 4.0}},
        {"team": 2, "pos": "FWD", "totals": {"expected_goals": 2.0}},
        {"team": 1, "pos": "GKP", "totals": {"expected_goals_conceded": 2.0}},
        {"team": 2, "pos": "GKP", "totals": {"expected_goals_conceded": 4.0}},
        {"team": 1, "pos": "DEF", "totals": {"expected_goals_conceded": 99.0}},   # outfield xGC ignored
    ]
    fx = [{"team_h": 1, "team_a": 2, "team_h_score": 2, "team_a_score": 1},
          {"team_h": 2, "team_a": 1, "team_h_score": 1, "team_a_score": 1}]
    st = M.team_strengths(players, fx)
    assert isclose(st["L"], 1.5)
    assert isclose(st["A"][1], (4.0 / 2) / 1.5)
    assert isclose(st["D"][1], (2.0 / 2) / 1.5)
    assert isclose(st["D"][2], (4.0 / 2) / 1.5)
    # home 3 goals in 2 matches, away 2; per team per match 1.25
    assert isclose(st["h_home"], 1.5 / 1.25)
    assert isclose(st["h_away"], 1.0 / 1.25)
    lam_for, lam_against, mult = M.fixture_lambdas(1, 2, True, st)
    assert isclose(lam_against, 1.5 * st["A"][2] * st["D"][1] * st["h_away"])
    assert isclose(mult, st["D"][2] * st["h_home"])


# ── 4. Expected points for one fixture ───────────────────────────────────────

def test_xpts_fixture_defender_by_hand():
    mins = {"p_plays": 1.0, "p60": 1.0, "e_mins": 90.0, "mins_if_plays": 90.0}
    rates = {"expected_goals": 0.1, "expected_assists": 0.1, "defensive_contribution": 10.0,
             "saves": 0.0, "bonus": 0.2}
    r = M.xpts_fixture("DEF", mins, rates, lam_against=1.0, attack_mult=1.0)
    c = r["components"]
    assert isclose(c["appearance"], 2.0)
    assert isclose(c["goals"], 0.1 * 6, abs_tol=1e-4)
    assert isclose(c["assists"], 0.1 * 3, abs_tol=1e-4)
    assert isclose(c["clean_sheet"], exp(-1) * 4, abs_tol=1e-4)
    assert isclose(c["conceded"], -sum((k // 2) * pmf(k, 1.0) for k in range(30)), abs_tol=1e-4)
    assert isclose(c["defcon"], 2 * (1 - sum(pmf(k, 10.0) for k in range(10))), abs_tol=1e-4)
    assert c["saves"] == 0.0
    assert isclose(c["bonus"], 0.2)
    assert isclose(r["total"], sum(c.values()), abs_tol=1e-3)


def test_xpts_fixture_goalkeeper_saves_and_no_defcon():
    mins = {"p_plays": 1.0, "p60": 1.0, "e_mins": 90.0, "mins_if_plays": 90.0}
    rates = {"expected_goals": 0.0, "expected_assists": 0.0, "defensive_contribution": 50.0,
             "saves": 3.0, "bonus": 0.0}
    c = M.xpts_fixture("GKP", mins, rates, 1.2, 1.0)["components"]
    assert c["defcon"] == 0.0
    assert isclose(c["saves"], sum((k // 3) * pmf(k, 3.0) for k in range(40)), abs_tol=1e-4)


def test_xpts_fixture_forward_scales_with_minutes_and_opponent():
    rates = {"expected_goals": 0.6, "expected_assists": 0.2, "defensive_contribution": 2.0, "saves": 0, "bonus": 0.4}
    full = M.xpts_fixture("FWD", {"p_plays": 1, "p60": 1, "e_mins": 90, "mins_if_plays": 90}, rates, 1.0, 1.0)
    half = M.xpts_fixture("FWD", {"p_plays": .5, "p60": .5, "e_mins": 45, "mins_if_plays": 90}, rates, 1.0, 1.0)
    weak = M.xpts_fixture("FWD", {"p_plays": 1, "p60": 1, "e_mins": 90, "mins_if_plays": 90}, rates, 1.0, 1.5)
    assert isclose(half["components"]["goals"], full["components"]["goals"] / 2, abs_tol=1e-4)
    assert isclose(weak["components"]["goals"], full["components"]["goals"] * 1.5, abs_tol=1e-4)
    assert full["components"]["clean_sheet"] == 0.0          # FWD clean sheet worth 0


# ── 5. Gameweek ──────────────────────────────────────────────────────────────

def test_xpts_gameweek_double_blank_and_predicted_move():
    fx = {101: 5.0, 102: 4.0, 103: 3.0}
    probs = {101: {20: 1.0}, 102: {20: 1.0}, 103: {21: 0.7, 24: 0.3}}
    assert isclose(M.xpts_gameweek(fx, probs, 20), 9.0)        # confirmed double
    assert isclose(M.xpts_gameweek(fx, probs, 22), 0.0)        # blank
    assert isclose(M.xpts_gameweek(fx, probs, 21), 2.1)        # 70% it stays
    assert isclose(M.xpts_gameweek(fx, probs, 24), 0.9)        # 30% it moves here


# ── 6. Squad value ───────────────────────────────────────────────────────────

def test_squad_value():
    v = M.squad_value_gw([5] * 11, captain_xpts=8, bench_xpts=[2, 2, 2, 2], bench_weight=0.1)
    assert isclose(v, 55 + 8 + 0.8)
    v_tc = M.squad_value_gw([5] * 11, 8, [2, 2, 2, 2], 0.1, triple_captain=True)
    assert isclose(v_tc, 55 + 16 + 0.8)
    assert isclose(M.squad_value([60, 60], [0, 1], discount=0.9), 60 + 0.9 * (60 - 4))
