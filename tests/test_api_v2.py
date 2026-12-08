"""The /api/v2 routes, end to end through Flask, on the synthetic season."""
import pytest

import api_v2
import app as app_module
from fplcore import fixtures as FX
from fplcore import fpl_client as C
from tests.sample_data import make_season


@pytest.fixture()
def client(monkeypatch):
    d = make_season()
    monkeypatch.setattr(C, "bootstrap", lambda: d["bootstrap"])
    monkeypatch.setattr(C, "fixtures", lambda: d["fixtures"])
    monkeypatch.setattr(C, "histories", lambda boot, ids=None: d["histories"])
    monkeypatch.setattr(FX, "load_external", lambda path=None: d["ext"])
    monkeypatch.setattr(api_v2.RF, "needs_refresh", lambda path=None: False)
    owned = None

    def picks(team_id, gw):
        return {"picks": [{"element": i} for i in owned], "entry_history": {"bank": 15}}
    monkeypatch.setattr(C, "entry_picks", picks)
    api_v2._memo["key"] = None
    c = app_module.app.test_client()
    # a legal squad to load as "my team"
    r = c.post("/api/v2/optimise", json={"mode": "wildcard", "budget": 980})
    owned = r.get_json()["options"][0]["final_squad"]
    return c


def test_fixtures_route(client):
    r = client.get("/api/v2/fixtures")
    body = r.get_json()
    assert r.status_code == 200 and body["gw"] == 15
    assert any(m["reason"] == "EFL Cup Final" for m in body["moves"])
    assert set(body["clubs"]["ARS"]["28"]) == {"p_blank", "p_double", "expected"}


def test_xpts_route_sorted_with_breakdown(client):
    body = client.get("/api/v2/xpts?horizon=4").get_json()
    xs = [p["xpts"]["15"] for p in body["players"]]
    assert xs == sorted(xs, reverse=True)
    top = body["players"][0]
    assert top["next"] and "components" in top["next"][0]


def test_optimise_transfers_from_my_team(client):
    r = client.post("/api/v2/optimise", json={"mode": "transfers", "team_id": 123, "free_transfers": 2, "horizon": 3})
    body = r.get_json()
    assert r.status_code == 200, body
    first = body["options"][0]["plan"][0]
    assert first["free_transfers"] == 2
    assert body["settings"]["bank"] == 15


def test_optimise_bad_mode_is_a_400(client):
    r = client.post("/api/v2/optimise", json={"mode": "nonsense"})
    assert r.status_code == 400 and "Unknown mode" in r.get_json()["error"]


def test_planner_route_and_saved_plans(client, tmp_path, monkeypatch):
    monkeypatch.setattr(api_v2, "PLANS_FILE", str(tmp_path / "plans.json"))
    r = client.post("/api/v2/planner", json={"team_id": 123, "free_transfers": 1, "plan_horizon": 3})
    body = r.get_json()
    assert r.status_code == 200, body
    assert body["board"][0]["gw"] == 15 and body["board"][-1]["gw"] == 38
    plan = {"auto": True, "bench_boost_gw": 17, "moves": {}}
    assert "A" in client.post("/api/v2/plans", json={"team_id": 123, "name": "A", "plan": plan}).get_json()
    client.post("/api/v2/plans", json={"team_id": 123, "name": "B", "plan": plan})
    client.post("/api/v2/plans", json={"team_id": 123, "name": "C", "plan": plan})
    r = client.post("/api/v2/plans", json={"team_id": 123, "name": "D", "plan": plan})
    assert r.status_code == 400
    saved = client.get("/api/v2/plans?team_id=123").get_json()
    assert set(saved) == {"A", "B", "C"} and saved["A"]["bench_boost_gw"] == 17
    # reload + reprice: the saved plan feeds straight back into the planner
    r = client.post("/api/v2/planner", json={"team_id": 123, "plan_horizon": 3, "plan": saved["A"]})
    assert next(g for g in r.get_json()["board"] if g["gw"] == 17)["chip"] == "bench_boost"
    assert set(client.delete("/api/v2/plans?team_id=123&name=A").get_json()) == {"B", "C"}


def test_fixture_ticker(client):
    body = client.get("/api/v2/fixtures").get_json()
    ars = body["ticker"]["ARS"]
    cells = [c for g in body["gws"] for c in ars[str(g)]]
    assert cells and all(0 < c["cs"] < 1 and c["xg_for"] > 0 for c in cells)
    assert body["names"]["ARS"] == "Arsenal"


def test_myteam_route(client):
    body = client.post("/api/v2/myteam", json={"team_id": 123}).get_json()
    assert len(body["players"]) == 15 and sum(p["xi"] for p in body["players"]) == 11
    assert sum(p["captain"] for p in body["players"]) == 1
    cap = next(p for p in body["players"] if p["captain"])
    assert cap["xpts_next"] == max(p["xpts_next"] for p in body["players"] if p["xi"])
    assert body["captains"][0]["id"] == cap["id"]


def test_replay_route(client, tmp_path, monkeypatch):
    monkeypatch.setattr(api_v2, "REPLAY_FILE", str(tmp_path / "replay.json"))
    assert client.get("/api/v2/replay").get_json()["summary"] is None
    rep = client.post("/api/v2/replay", json={"from": 10, "with_old": False}).get_json()
    assert rep["summary"]["new xPts"]["pearson"] is not None
    assert client.get("/api/v2/replay").get_json()["to"] == 14
