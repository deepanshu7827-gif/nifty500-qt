import numpy as np, pandas as pd

def bars(rows, start="2024-01-01"):
    """rows: list of (open, high, low, close). Returns o,h,l,c arrays."""
    a = np.array(rows, float); return a[:, 0], a[:, 1], a[:, 2], a[:, 3]

def flat(n, px=100.0, rng=0.5):
    return [(px, px + rng, px - rng, px)] * n

PLAN = dict(hi=103.0, stop=95.0)   # signal bar index 0; entry at bar 1 open
