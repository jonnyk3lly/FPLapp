"""FF Model core: fixture feed, maths and optimiser.

Layers (each only reads from the one above):
    fpl_client  -> FPL API with a per-gameweek disk cache
    fixtures    -> P(fixture is played in GW g), from FPL fixtures + cup/European feed
    maths       -> expected points per player per fixture and per gameweek
    optimiser   -> squad, XI, captain and transfers that maximise squad value
"""
