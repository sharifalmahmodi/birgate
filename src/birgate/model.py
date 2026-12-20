"""Auditable JSON model: gradient-boosted stumps trained from scratch in
scripts/train.py (numpy only there), evaluated here with the standard
library only. Platt calibration and the safety odds-inflation kappa ship
inside the same JSON so every number in a report can be traced."""
import json
import math
import os

from .features import FEATURES

_PATH = os.path.join(os.path.dirname(__file__), "data", "model.json")
_cache = None


def load_model(path=None):
    global _cache
    if path is None and _cache is not None:
        return _cache
    with open(path or _PATH, encoding="utf-8") as fh:
        model = json.load(fh)
    if path is None:
        _cache = model
    return model


def predict_proba(feats, model=None):
    model = model or load_model()
    score = model["init"]
    x = [float(feats[name]) for name in FEATURES]
    for stump in model["stumps"]:
        score += model["lr"] * (stump["left"] if x[stump["f"]] <= stump["thr"]
                                else stump["right"])
    a, b = model["platt"]["a"], model["platt"]["b"]
    z = a * score + b
    return 1.0 / (1.0 + math.exp(-max(-35.0, min(35.0, z))))


def safety_upper(p, model=None):
    """Odds-space safety inflation used by the well gate.

    kappa is calibrated in scripts/train.py on held-out wells so that
    wells the gate clears as STABLE/WATCH realise a critical crossing
    within 180 days at most at the declared tolerance. Inflating odds,
    not probability, can never push p past 1 and bites hardest in the
    mid-range where the decision actually flips.
    """
    model = model or load_model()
    kappa = float(model.get("safety_kappa", 1.0))
    p = min(max(p, 1e-6), 1 - 1e-6)
    odds = kappa * p / (1.0 - p)
    return odds / (1.0 + odds)
