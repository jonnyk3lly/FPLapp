"""FPL points per action. Check against the official rules page each season.

2026/27: defensive contributions stay at 2 points for 10 (DEF) or 12 (MID/FWD)
clearances, blocks, interceptions, tackles (+ recoveries for MID/FWD).
Goalkeeper goal value matches the figure used in the locked Oct 2026 spec.
"""

POSITIONS = ("GKP", "DEF", "MID", "FWD")

SCORING = {
    "appearance_any": 1,      # played 1-59 minutes
    "appearance_60": 1,       # extra point for 60+ minutes (2 in total)
    "goal": {"GKP": 10, "DEF": 6, "MID": 5, "FWD": 4},
    "assist": 3,
    "clean_sheet": {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0},
    "conceded_per_2": {"GKP": -1, "DEF": -1, "MID": 0, "FWD": 0},
    "saves_per_3": {"GKP": 1, "DEF": 0, "MID": 0, "FWD": 0},
    "defcon_points": 2,
    "defcon_threshold": {"GKP": None, "DEF": 10, "MID": 12, "FWD": 12},
}

HIT_COST = 4                  # points per transfer beyond the free ones
SQUAD_SHAPE = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
XI_LIMITS = {"GKP": (1, 1), "DEF": (3, 5), "MID": (2, 5), "FWD": (1, 3)}
MAX_PER_CLUB = 3
MAX_FREE_TRANSFERS = 5
