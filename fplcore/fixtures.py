"""P(fixture f is played in gameweek g), for every remaining PL fixture.

Inputs: FPL bootstrap (events, teams), FPL fixtures, and the external feed of
cup and European matches written by refresh_fixtures.py.

Three rules (see the plan doc, "Fixture data feed"):
 1. Clash      a PL fixture moves when either club has a cup match within
               CLASH_WINDOW_DAYS of it. P = chance the club is in that tie.
 2. Still in   chance a club reaches a cup round = product of its chances of
               winning each tie before it. Known opponent: Elo on FPL strength.
               Unknown opponent: UNKNOWN_TIE_WIN_P.
 3. Landing    a moved (or already unscheduled) fixture lands in the first
               later gameweek where neither club has an external match and
               neither already plays twice.
When the FPL feed gives a fixture its gameweek, that is taken as confirmed.
"""
import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone

from . import settings as S


# ── Team names ───────────────────────────────────────────────────────────────

def _norm(name):
    n = (name or "").lower().replace("&", "and")
    n = re.sub(r"\b(a?fc|cf)\b", "", n)
    n = re.sub(r"[^a-z0-9' ]", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def team_lookup(teams):
    """Map any provider spelling to the FPL team id."""
    by_norm = {}
    for t in teams:
        for key in (t["name"], t.get("short_name", "")):
            by_norm[_norm(key)] = t["id"]
    for alias, fpl_name in S.TEAM_ALIASES.items():
        tid = by_norm.get(_norm(fpl_name))
        if tid:
            by_norm[_norm(alias)] = tid

    def find(name):
        return by_norm.get(_norm(name)) or by_norm.get(_norm(S.TEAM_ALIASES.get(_norm(name), "")))
    return find


def _dt(s):
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


# ── External feed ────────────────────────────────────────────────────────────

def load_external(path=S.EXT_FIXTURES_FILE):
    if not os.path.exists(path):
        return {"fetched_at": None, "source": None, "matches": [], "rounds": []}
    with open(path) as fh:
        return json.load(fh)


def team_ratings(teams):
    """Elo-style rating per FPL team from its own strength fields."""
    r = {t["id"]: (t.get("strength_overall_home", 1000) + t.get("strength_overall_away", 1000)) / 2 for t in teams}
    non_pl = (min(r.values()) if r else 1000) - S.NON_PL_RATING_GAP
    return r, non_pl


def p_win_tie(own, opp):
    return 1.0 / (1.0 + 10 ** ((opp - own) / S.ELO_SCALE))


def cup_presence(ext, teams):
    """For every PL club and every dated external match or round it might play:
    (date, competition, round, P(club plays it)).

    ext["matches"]: drawn ties, {"competition","round","round_index","date",
    "home","away","status","winner"}.
    ext["rounds"]: future rounds not drawn yet, {"competition","round",
    "round_index","date"}.
    """
    find = team_lookup(teams)
    ratings, non_pl = team_ratings(teams)
    pl_ids = {t["id"] for t in teams}

    def rating(name):
        tid = find(name)
        return ratings[tid] if tid in pl_ids else non_pl

    by_comp = defaultdict(list)
    for m in ext.get("matches", []):
        by_comp[m["competition"]].append(m)
    rounds_by_comp = defaultdict(list)
    for r in ext.get("rounds", []):
        rounds_by_comp[r["competition"]].append(r)

    out = defaultdict(list)   # team_id -> [(date, comp, round, p)]
    for comp in set(by_comp) | set(rounds_by_comp):
        matches = by_comp.get(comp, [])
        alive = {}            # team_id -> P(still in) after the latest known round
        last_round = {}       # team_id -> round_index of that round
        for m in sorted(matches, key=lambda x: x.get("round_index", 0)):
            for side, other in (("home", "away"), ("away", "home")):
                tid = find(m[side])
                if tid not in pl_ids:
                    continue
                if m.get("date"):
                    out[tid].append((_dt(m["date"]), comp, m["round"], 1.0))
                if m.get("status") == "FT" and m.get("winner"):
                    alive[tid] = 1.0 if m["winner"] == side else 0.0
                else:
                    alive[tid] = p_win_tie(rating(m[side]), rating(m[other]))
                last_round[tid] = m.get("round_index", 0)
        # Domestic cups only: future undrawn rounds. European league phases
        # are fully dated in the feed, and knockout rounds use known ties.
        for r in sorted(rounds_by_comp.get(comp, []), key=lambda x: x.get("round_index", 0)):
            if not r.get("date"):
                continue
            for tid, p in alive.items():
                if r.get("round_index", 0) <= last_round.get(tid, -1) or p <= 0:
                    continue
                steps = r["round_index"] - last_round[tid] - 1
                p_reach = p * (S.UNKNOWN_TIE_WIN_P ** max(steps, 0))
                out[tid].append((_dt(r["date"]), comp, r["round"], round(p_reach, 4)))
    return out


# ── Calendar ─────────────────────────────────────────────────────────────────

def gw_windows(events):
    """GW g covers [deadline_g, deadline_{g+1})."""
    evs = sorted((e for e in events if e.get("deadline_time")), key=lambda e: e["id"])
    wins = {}
    for i, e in enumerate(evs):
        start = _dt(e["deadline_time"])
        end = _dt(evs[i + 1]["deadline_time"]) if i + 1 < len(evs) else None
        wins[e["id"]] = (start, end)
    return wins


def _gw_of(dt, windows):
    for g, (s, e) in windows.items():
        if dt >= s and (e is None or dt < e):
            return g
    return None


def build_calendar(bootstrap, fpl_fixtures, ext, current_gw):
    """Returns {"probs": {fixture_id: {gw: p}}, "teams": {team_id: {gw:
    {"p_blank","p_double","expected"}}}, "moves": [...], "feed": {...}}."""
    teams = bootstrap["teams"]
    windows = gw_windows(bootstrap["events"])
    presence = cup_presence(ext, teams)
    last_gw = max(windows) if windows else 38

    remaining = [f for f in fpl_fixtures if not f.get("finished")
                 and (f.get("event") is None or f["event"] >= current_gw)]

    # Gameweeks where each club has an external match (blocks a landing slot).
    ext_busy = defaultdict(set)
    for tid, items in presence.items():
        for dt, comp, rnd, p in items:
            if dt and p >= 0.5:
                g = _gw_of(dt, windows)
                if g:
                    ext_busy[tid].add(g)

    pl_count = defaultdict(lambda: defaultdict(int))
    for f in remaining:
        if f.get("event"):
            pl_count[f["team_h"]][f["event"]] += 1
            pl_count[f["team_a"]][f["event"]] += 1

    def landing(f, after_gw):
        for g in range(after_gw + S.MIN_RESCHEDULE_GAP, last_gw + 1):
            if g < current_gw:
                continue
            h, a = f["team_h"], f["team_a"]
            if g in ext_busy[h] or g in ext_busy[a]:
                continue
            if pl_count[h][g] >= 2 or pl_count[a][g] >= 2:
                continue
            return g
        return None

    probs, moves = {}, []
    for f in remaining:
        g = f.get("event")
        if g is None:
            # Already postponed by the league, waiting for a new date.
            land = landing(f, current_gw)
            probs[f["id"]] = {land: 1.0} if land else {}
            moves.append({"fixture": f["id"], "from": None, "to": land, "p": 1.0, "reason": "postponed, no GW yet"})
            if land:
                pl_count[f["team_h"]][land] += 1
                pl_count[f["team_a"]][land] += 1
            continue
        ko = _dt(f.get("kickoff_time"))
        p_stay, reasons = 1.0, []
        for tid in (f["team_h"], f["team_a"]):
            p_clash = 0.0
            for dt, comp, rnd, p in presence.get(tid, []):
                if dt and ko and abs((dt - ko).total_seconds()) <= S.CLASH_WINDOW_DAYS * 86400:
                    p_clash = max(p_clash, p)
                    reasons.append(f"{comp} {rnd}")
            p_stay *= (1.0 - p_clash)
        p_move = round(1.0 - p_stay, 4)
        if p_move <= 0:
            probs[f["id"]] = {g: 1.0}
            continue
        land = landing(f, g)
        probs[f["id"]] = {g: round(p_stay, 4)}
        if land:
            probs[f["id"]][land] = round(probs[f["id"]].get(land, 0) + p_move, 4)
        moves.append({"fixture": f["id"], "from": g, "to": land, "p": p_move, "reason": ", ".join(sorted(set(reasons)))})

    return {"probs": probs, "teams": team_summary(remaining, probs, current_gw, last_gw),
            "moves": moves, "feed": {"fetched_at": ext.get("fetched_at"), "source": ext.get("source")}}


def team_summary(remaining, probs, current_gw, last_gw):
    """Per club per GW: chance of a blank (0 fixtures), of a double (2+), and
    expected fixtures, treating each fixture's placement as independent."""
    per = defaultdict(lambda: defaultdict(list))
    for f in remaining:
        for g, p in probs.get(f["id"], {}).items():
            if g is None:
                continue
            per[f["team_h"]][g].append(p)
            per[f["team_a"]][g].append(p)
    out = {}
    for tid, gws in per.items():
        out[tid] = {}
        for g in range(current_gw, last_gw + 1):
            dist = [1.0]                       # P(n fixtures), by convolution
            for p in gws.get(g, []):
                new = [0.0] * (len(dist) + 1)
                for n, q in enumerate(dist):
                    new[n] += q * (1 - p)
                    new[n + 1] += q * p
                dist = new
            out[tid][g] = {"p_blank": round(dist[0], 4),
                           "p_double": round(sum(dist[2:]), 4),
                           "expected": round(sum(n * q for n, q in enumerate(dist)), 4)}
    return out
