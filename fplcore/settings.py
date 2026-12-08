"""Every tuning number in one place. Change here, nowhere else.

The four model constants (N, K, BENCH_WEIGHT, DISCOUNT) are the ones the
replay (replay.py) is meant to tune.
"""
import os

# ── Maths ────────────────────────────────────────────────────────────────────
N_RECENT_MATCHES = 6        # N: minutes model looks at the team's last N matches
SHRINK_K = 5.0              # k: full matches of position-average prior in per-90 rates
BENCH_WEIGHT = 0.1          # b: value of a bench point (1.0 with Bench Boost)
DISCOUNT = 0.9              # delta: weight of each later gameweek
MIN_MINUTES_FOR_PRIOR = 90  # players below this are left out of position averages
POISSON_MAX = 20            # upper limit when summing Poisson probabilities

# ── Fixture feed ─────────────────────────────────────────────────────────────
DATA_DIR = os.environ.get("FPL_DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data"))
EXT_FIXTURES_FILE = os.path.join(DATA_DIR, "fixtures_ext.json")
CACHE_DIR = os.path.join(DATA_DIR, "cache")

API_FOOTBALL_KEY = os.environ.get("API_FOOTBALL_KEY", "")
THESPORTSDB_KEY = os.environ.get("THESPORTSDB_KEY", "123")   # 123 = public free key
SEASON = int(os.environ.get("FPL_SEASON", "2026"))            # season start year

# Competitions pulled into the feed: our name -> provider ids.
# API-Football league ids: FA Cup 45, EFL Cup 48, UCL 2, UEL 3, UECL 848.
# TheSportsDB league ids: FA Cup 4482, EFL Cup 4570, UCL 4480, UEL 4481, UECL 5071.
COMPETITIONS = {
    "FA Cup":  {"api_football": 45,  "thesportsdb": 4482, "domestic": True},
    "EFL Cup": {"api_football": 48,  "thesportsdb": 4570, "domestic": True},
    "UCL":     {"api_football": 2,   "thesportsdb": 4480, "domestic": False},
    "UEL":     {"api_football": 3,   "thesportsdb": 4481, "domestic": False},
    "UECL":    {"api_football": 848, "thesportsdb": 5071, "domestic": False},
}

CLASH_WINDOW_DAYS = 2       # a cup match this close to a PL fixture postpones it
UNKNOWN_TIE_WIN_P = 0.5     # chance of winning a cup tie whose opponent is not drawn yet
ELO_SCALE = 400.0           # Elo formula scale on FPL strength ratings
NON_PL_RATING_GAP = 100     # non-Premier League sides: weakest PL rating minus this
MIN_RESCHEDULE_GAP = 1      # a moved fixture lands at least this many GWs later

# Provider team names -> FPL team "name". Anything not here is matched after
# normalising (lower case, without FC/AFC and punctuation).
TEAM_ALIASES = {
    "manchester city": "Man City",
    "manchester united": "Man Utd",
    "tottenham": "Spurs",
    "tottenham hotspur": "Spurs",
    "nottingham forest": "Nott'm Forest",
    "wolverhampton wanderers": "Wolves",
    "wolverhampton": "Wolves",
    "brighton and hove albion": "Brighton",
    "brighton hove albion": "Brighton",
    "newcastle united": "Newcastle",
    "west ham united": "West Ham",
    "leeds united": "Leeds",
    "afc bournemouth": "Bournemouth",
    "sheffield united": "Sheffield Utd",
    "leicester city": "Leicester",
    "ipswich town": "Ipswich",
    "luton town": "Luton",
    "norwich city": "Norwich",
    "west bromwich albion": "West Brom",
    "coventry city": "Coventry",
    "hull city": "Hull",
    "stoke city": "Stoke",
}

# ── Optimiser ────────────────────────────────────────────────────────────────
POOL_PER_POSITION = 80      # candidates kept per position before solving (speed only)
SOLVER_TIME_LIMIT = 60      # seconds

PRESETS = {
    "wildcard":  {"horizon": 6, "transfer_mode": "single",  "free_transfers": None},
    "freehit":   {"horizon": 1, "transfer_mode": "single",  "free_transfers": None},
    "transfers": {"horizon": 4, "transfer_mode": "rolling", "free_transfers": 1},
    "preseason": {"horizon": 6, "transfer_mode": "single",  "free_transfers": None},
}
