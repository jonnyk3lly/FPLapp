"""Blank and double rules in fixtures.py."""
from math import isclose

from fplcore import fixtures as FX
from fplcore import settings as S
from tests.sample_data import make_season


def _cal(ext=None, gw=15):
    d = make_season()
    if ext is not None:
        d["ext"] = ext
    return d, FX.build_calendar(d["bootstrap"], d["fixtures"], d["ext"], gw)


def test_every_fixture_probability_sums_to_one():
    d, cal = _cal()
    for fid, by_gw in cal["probs"].items():
        assert isclose(sum(by_gw.values()), 1.0, abs_tol=1e-3), fid


def test_no_feed_means_every_fixture_stays_put():
    d, cal = _cal(ext={"matches": [], "rounds": []})
    for f in d["fixtures"]:
        if not f["finished"] and f["event"]:
            assert cal["probs"][f["id"]] == {f["event"]: 1.0}


def test_postponed_fixture_without_gw_gets_a_landing_slot():
    d, cal = _cal()
    f = next(f for f in d["fixtures"] if f["event"] is None)
    (gw, p), = cal["probs"][f["id"]].items()
    assert p == 1.0 and gw >= 15 + S.MIN_RESCHEDULE_GAP


def test_drawn_cup_tie_on_pl_weekend_is_a_certain_blank():
    d, cal = _cal()
    teams = {t["name"]: t["id"] for t in d["bootstrap"]["teams"]}
    city = teams["Man City"]
    f = next(f for f in d["fixtures"] if f["event"] == 21 and city in (f["team_h"], f["team_a"]))
    probs = cal["probs"][f["id"]]
    assert probs.get(21, 0) == 0
    assert sum(p for g, p in probs.items() if g > 21) == 1.0
    assert cal["teams"][city][21]["p_blank"] == 1.0


def test_undrawn_final_uses_semi_final_odds():
    d, cal = _cal()
    teams = {t["id"]: t for t in d["bootstrap"]["teams"]}
    names = {t["name"]: t["id"] for t in teams.values()}
    ratings, _ = FX.team_ratings(d["bootstrap"]["teams"])
    p_ars = FX.p_win_tie(ratings[names["Arsenal"]], ratings[names["Leeds"]])
    ars = names["Arsenal"]
    gw = 28                                         # the final's weekend in the sample feed
    f = next(f for f in d["fixtures"] if f["event"] == gw and ars in (f["team_h"], f["team_a"]))
    assert isclose(1 - cal["probs"][f["id"]][gw], p_ars, abs_tol=1e-3)


def test_unknown_opponent_rounds_halve_each_step():
    d, cal = _cal()
    city = next(t["id"] for t in d["bootstrap"]["teams"] if t["name"] == "Man City")
    pres = FX.cup_presence(d["ext"], d["bootstrap"]["teams"])
    qf = [p for dt, comp, rnd, p in pres[city] if rnd == "Quarter-finals"]
    ratings, non_pl = FX.team_ratings(d["bootstrap"]["teams"])
    want = FX.p_win_tie(ratings[city], non_pl) * S.UNKNOWN_TIE_WIN_P ** 2   # R3 tie, then R4 and R5 unknown
    assert isclose(qf[0], want, abs_tol=1e-3)


def test_eliminated_club_has_no_later_rounds():
    d, _ = _cal()
    pres = FX.cup_presence(d["ext"], d["bootstrap"]["teams"])
    wolves = next(t["id"] for t in d["bootstrap"]["teams"] if t["name"] == "Wolves")
    assert all(rnd == "Quarter-finals" for dt, comp, rnd, p in pres.get(wolves, []))


def test_team_name_matching():
    d = make_season()
    find = FX.team_lookup(d["bootstrap"]["teams"])
    ids = {t["name"]: t["id"] for t in d["bootstrap"]["teams"]}
    assert find("Manchester City") == ids["Man City"]
    assert find("Tottenham Hotspur") == ids["Spurs"]
    assert find("Nottingham Forest") == ids["Nott'm Forest"]
    assert find("Brighton & Hove Albion") == ids["Brighton"]
    assert find("Arsenal FC") == ids["Arsenal"]
    assert find("Stockport County") is None


def test_team_summary_double_and_blank_probabilities():
    remaining = [{"id": 1, "team_h": 1, "team_a": 2}, {"id": 2, "team_h": 1, "team_a": 3}]
    probs = {1: {5: 1.0}, 2: {5: 0.5, 6: 0.5}}
    out = FX.team_summary(remaining, probs, 5, 6)
    assert isclose(out[1][5]["p_double"], 0.5)
    assert isclose(out[1][5]["expected"], 1.5)
    assert isclose(out[3][5]["p_blank"], 0.5)
    assert isclose(out[2][6]["p_blank"], 1.0)
