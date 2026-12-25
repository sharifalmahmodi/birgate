"""Auditable JSON model: gradient-boosted stumps trained from scratch in
scripts/train.py (numpy only there), evaluated here with the standard
library only. Platt calibration and the safety odds-inflation kappa ship
inside the same JSON so every number in a report can be traced.

0.4.0 artifact contract: the artifact is validated whole on load (and when
a caller passes a model dict in) and refused by field name if malformed.
Before 0.4.0 nothing was validated: a missing safety_kappa silently
defaulted to 1.0 (removing the safety inflation), a missing
regional_slope_m_yr silently defaulted in the CLI, and the features list
was never compared with FEATURES. Schema catches structural/physical
nonsense; the embedded sha256 catches schema-valid-but-wrong values.
Neither is claimed to do the other's job (counts in
docs/artifact-integrity.json).
"""
import hashlib
import json
import math
import os

from .features import FEATURES

_PATH = os.path.join(os.path.dirname(__file__), "data", "model.json")
_cache = None
_validated_ids = set()
_TOP_KEYS = {"init", "lr", "stumps", "platt", "safety_kappa",
             "regional_slope_m_yr", "features", "trained_on", "sha256"}


class ModelContractError(ValueError):
    """Raised when a model artifact fails schema/checksum validation (0.4.0)."""


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def artifact_sha256(model):
    body = {k: v for k, v in model.items() if k != "sha256"}
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def model_fingerprint(model):
    return artifact_sha256(model)[:16]


def validate_model(model, check_checksum=True):
    problems = []
    if not isinstance(model, dict):
        raise ModelContractError(f"model: expected object, got {type(model).__name__}")
    unknown = sorted(set(model) - _TOP_KEYS)
    if unknown:
        problems.append(f"unknown top-level keys {unknown}")
    missing = sorted(_TOP_KEYS - set(model))
    if missing:
        problems.append(f"missing top-level keys {missing}")
    if model.get("features") != FEATURES:
        problems.append("features: does not match birgate.features.FEATURES exactly")
    if not _finite(model.get("init")):
        problems.append("init: not a finite number")
    if not _finite(model.get("lr")) or model.get("lr", 0) <= 0:
        problems.append("lr: need finite lr > 0")
    stumps = model.get("stumps")
    if not isinstance(stumps, list) or not stumps:
        problems.append("stumps: must be a non-empty list")
    else:
        for i, st in enumerate(stumps):
            if (not isinstance(st, dict) or set(st) != {"f", "thr", "left", "right"}
                    or not isinstance(st.get("f"), int) or isinstance(st.get("f"), bool)
                    or not 0 <= st.get("f", -1) < len(FEATURES)
                    or not all(_finite(st.get(k)) for k in ("thr", "left", "right"))):
                problems.append(f"stumps[{i}]: invalid stump")
                break
    platt = model.get("platt")
    if (not isinstance(platt, dict) or set(platt) != {"a", "b"}
            or not _finite(platt.get("a")) or not _finite(platt.get("b"))
            or platt.get("a", 0) <= 0):
        problems.append("platt: need finite a > 0 and finite b")
    kappa = model.get("safety_kappa")
    if not _finite(kappa) or kappa < 1:
        problems.append("safety_kappa: need finite safety_kappa >= 1 "
                        "(missing kappa must never silently remove the safety inflation)")
    if not _finite(model.get("regional_slope_m_yr")):
        problems.append("regional_slope_m_yr: need a finite number "
                        "(missing slope must never silently default)")
    trained = model.get("trained_on")
    if not isinstance(trained, dict) or not trained:
        problems.append("trained_on: must be a non-empty object")
    else:
        for key in ("wells", "samples"):
            v = trained.get(key)
            if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
                problems.append(f"trained_on.{key}: must be a positive integer")
        if not isinstance(trained.get("source"), str) or not trained.get("source"):
            problems.append("trained_on.source: must be a non-empty string")
    if problems:
        raise ModelContractError("invalid model artifact: " + "; ".join(problems))
    if check_checksum and model.get("sha256") != artifact_sha256(model):
        raise ModelContractError(
            "sha256: artifact checksum mismatch (schema-valid but not the shipped model)")
    return model


def load_model(path=None):
    global _cache
    if path is None and _cache is not None:
        return _cache
    with open(path or _PATH, encoding="utf-8") as fh:
        model = json.load(fh)
    validate_model(model)
    _validated_ids.add(id(model))
    if path is None:
        _cache = model
    return model


def _checked(model):
    model = model or load_model()
    if id(model) not in _validated_ids:
        validate_model(model)
        _validated_ids.add(id(model))
    return model


def predict_proba(feats, model=None):
    model = _checked(model)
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
    model = _checked(model)
    kappa = float(model["safety_kappa"])
    p = min(max(p, 1e-6), 1 - 1e-6)
    odds = kappa * p / (1.0 - p)
    return odds / (1.0 + odds)
