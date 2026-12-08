"""Season planner board, pencilled moves and chips."""
from collections import Counter

import pytest

from fplcore import optimiser as O
from fplcore import planner as P
from fplcore.scoring import XI_LIMITS
from tests.sample_data import make_season


@pytest.fixture(scope="module")
def season():
    d = make_season()
    players = [{"id": e["id"], "name": e["web_name"], "pos": "GDMF"[e["element_type"] - 1],
                "team": e["team"], "price": e["now_cost"], "xpts": {}} for e in d["bootstrap"]["elements"]]
    # a legal starting squad from a wildcard on the same data
    from fplcore import fixtures as FX, maths as M
    cal = FX.build_calendar(d["bootstrap"], d["fixtures"], d["ext"], 15)
    model, _ = M.build_model(d["bootstrap"]["elements"], d["histories"], d["fixtures"], cal["probs"], list(range(15, 21)))
    for p in players:
        p["pos"], p["xpts"] = model[p["id"]]["pos"], model[p["id"]]["xpts"]
    owned = O.optimise(players, list(range(15, 21)), opts={"mode": "wildcard", "budget": 980})["options"][0]["final_squad"]
    d["owned"] = owned
    return d


def build(season, **kw):
    return P.build_board(season["bootstrap"], season["fixtures"], season["histories"], season["ext"],
                         owned=season["owned"], bank=20, free_transfers=1, **kw)


def test_board_runs_to_gw38_with_legal_xis(season):
    b = build(season, plan_horizon=4)
    assert [r["gw"] for r in b["board"]] == list(range(15, 39))
    assert sum(r["planned"] for r in b["board"]) == 4
    for r in b["board"]:
        xi = [p for p in r["players"] if p["xi"]]
        assert len(r["players"]) == 15 and len(xi) == 11
        shape = Counter(p["pos"] for p in xi)
        for pos, (lo, hi) in XI_LIMITS.items():
            assert lo <= shape.get(pos, 0) <= hi
        assert sum(p["captain"] for p in r["players"]) == 1


def test_board_shows_fixture_chances(season):
    b = build(season, plan_horizon=2)
    risky = [(r["gw"], p) for r in b["board"] for p in r["players"] if p["state"] == "risk"]
    for gw, p in risky:
        assert any(f["p"] < 1 for f in p["fixtures"])
    assert any(m["reason"] == "EFL Cup Final" for m in b["moves"])


def test_pencilled_moves_only(season):
    owned = season["owned"]
    out_id = owned[-1]
    els = {e["id"]: e for e in season["bootstrap"]["elements"]}
    pos = els[out_id]["element_type"]
    cand = next(e["id"] for e in season["bootstrap"]["elements"]
                if e["element_type"] == pos and e["id"] not in owned and e["now_cost"] <= els[out_id]["now_cost"]
                and sum(1 for o in owned if els[o]["team"] == e["team"]) < 3)
    b = build(season, plan_horizon=3, plan={"moves": {16: {"in": [cand], "out": [out_id]}}, "auto": False})
    planned = {r["gw"]: r for r in b["board"] if r["planned"]}
    assert [m["id"] for m in planned[16]["in"]] == [cand]
    assert [m["id"] for m in planned[16]["out"]] == [out_id]
    assert not planned[15]["in"] and not planned[17]["in"]
    assert any(p["id"] == cand and p["bought"] for p in planned[16]["players"])


def test_chips(season):
    b = build(season, plan_horizon=4, plan={"bench_boost_gw": 16, "wildcard_gw": 17, "free_hit_gw": 18})
    rows = {r["gw"]: r for r in b["board"]}
    assert rows[16]["chip"] == "bench_boost" and rows[17]["chip"] == "wildcard" and rows[18]["chip"] == "free_hit"
    assert rows[17]["hits"] == 0
    # Free Hit: no transfers recorded that week; the real squad comes back after
    assert not rows[18]["in"] and not rows[18]["out"]
    real_18 = {p["id"] for p in rows[17]["players"]}
    assert {p["id"] for p in rows[19]["players"]} - real_18 == {m["id"] for m in rows[19]["in"]}


def test_impossible_pencil_raises(season):
    with pytest.raises(O.OptimiserError):
        build(season, plan_horizon=2, plan={"moves": {15: {"in": [999999], "out": [season["owned"][0]]}}})
