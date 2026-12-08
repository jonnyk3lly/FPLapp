"""Every squad the optimiser returns must be legal and respect its settings."""
from collections import Counter

import pytest

from fplcore import fixtures as FX
from fplcore import maths as M
from fplcore import optimiser as O
from fplcore.scoring import SQUAD_SHAPE, XI_LIMITS
from tests.sample_data import make_season

GWS = list(range(15, 21))


@pytest.fixture(scope="module")
def players():
    d = make_season()
    b = d["bootstrap"]
    cal = FX.build_calendar(b, d["fixtures"], d["ext"], 15)
    model, _ = M.build_model(b["elements"], d["histories"], d["fixtures"], cal["probs"], GWS)
    return [{"id": e["id"], "name": e["web_name"], "pos": model[e["id"]]["pos"], "team": e["team"],
             "price": e["now_cost"], "xpts": model[e["id"]]["xpts"]} for e in b["elements"]]


def check_legal(step, by_id, max_per_club=3):
    squad = step["squad"]
    assert len(squad) == 15
    assert Counter(by_id[i]["pos"] for i in squad) == Counter(SQUAD_SHAPE)
    assert max(Counter(by_id[i]["team"] for i in squad).values()) <= max_per_club
    xi = step["xi"]
    assert len(xi) == 11 and set(xi) <= set(squad)
    shape = Counter(by_id[i]["pos"] for i in xi)
    for pos, (lo, hi) in XI_LIMITS.items():
        assert lo <= shape.get(pos, 0) <= hi
    assert step["captain"] in xi and step["vice"] in xi and step["captain"] != step["vice"]
    assert sorted(step["bench"]) == sorted(set(squad) - set(xi))


def test_wildcard_is_legal_and_in_budget(players):
    by_id = {p["id"]: p for p in players}
    r = O.optimise(players, GWS, opts={"mode": "wildcard", "budget": 1000})
    step = r["options"][0]["plan"][0]
    check_legal(step, by_id)
    assert step["cost"] <= 1000
    assert step["captain"] == max(step["xi"], key=lambda i: by_id[i]["xpts"][15])


def test_free_hit_beats_wildcard_on_its_own_gameweek(players):
    fh = O.optimise(players, GWS, opts={"mode": "freehit"})["options"][0]["plan"][0]["value"]
    wc = O.optimise(players, GWS, opts={"mode": "wildcard"})["options"][0]["plan"][0]["value"]
    assert fh >= wc - 1e-6


def test_settings_are_respected(players):
    by_id = {p["id"]: p for p in players}
    banned_team = 1
    cheap_mid = min((p for p in players if p["pos"] == "MID" and p["team"] != banned_team),
                    key=lambda p: p["xpts"][15])
    opts = {"mode": "wildcard", "locks": [cheap_mid["id"]], "banned_teams": [banned_team],
            "max_per_club": 2, "leave_in_bank": 30,
            "price_bands": [{"pos": "FWD", "min_price": 70, "min_count": 1}]}
    step = O.optimise(players, GWS, opts=opts)["options"][0]["plan"][0]
    check_legal(step, by_id, max_per_club=2)
    assert cheap_mid["id"] in step["squad"]
    assert all(by_id[i]["team"] != banned_team for i in step["squad"])
    assert step["cost"] <= 1000 - 30
    assert any(by_id[i]["pos"] == "FWD" and by_id[i]["price"] >= 70 for i in step["squad"])


def test_options_are_different_squads(players):
    r = O.optimise(players, GWS, opts={"mode": "freehit", "options": 3})
    squads = [frozenset(o["final_squad"]) for o in r["options"]]
    assert len(squads) == 3 and len(set(squads)) == 3
    values = [o["value"] for o in r["options"]]
    assert values == sorted(values, reverse=True)


def test_rolling_transfers_count_free_transfers_and_hits(players):
    by_id = {p["id"]: p for p in players}
    owned = O.optimise(players, GWS, opts={"mode": "wildcard", "budget": 950})["options"][0]["final_squad"]
    r = O.optimise(players, GWS, owned=owned, opts={"mode": "transfers", "horizon": 4, "bank": 50,
                                                    "free_transfers": 2})
    plan = r["options"][0]["plan"]
    ft = 2
    for step in plan:
        check_legal(step, by_id)
        moves = len(step["in"])
        assert len(step["out"]) == moves
        assert step["free_transfers"] == ft
        assert step["hits"] == max(0, moves - ft)
        assert step["bank"] >= 0
        ft = min(5, max(1, ft - moves + step["hits"] + 1))


def test_max_hits_zero_means_no_hits(players):
    owned = O.optimise(players, GWS, opts={"mode": "wildcard", "budget": 900})["options"][0]["final_squad"]
    r = O.optimise(players, GWS, owned=owned, opts={"mode": "transfers", "horizon": 3, "max_hits": 0,
                                                    "free_transfers": 1})
    assert all(s["hits"] == 0 for s in r["options"][0]["plan"])


def test_bad_settings_raise_clear_errors(players):
    with pytest.raises(O.OptimiserError):
        O.optimise(players, GWS, opts={"mode": "nonsense"})
    with pytest.raises(O.OptimiserError):
        O.optimise(players, GWS, opts={"mode": "transfers"})            # no squad given
    with pytest.raises(O.OptimiserError):
        O.optimise(players, GWS, opts={"mode": "wildcard", "budget": 300})
    with pytest.raises(O.OptimiserError):
        O.optimise(players, GWS, opts={"mode": "wildcard", "locks": [1], "banned_teams": [1]})
