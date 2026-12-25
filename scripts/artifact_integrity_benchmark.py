"""Artifact-integrity benchmark (0.4.0).

26 one-field mutations of the shipped model.json, scored on the real
highest-risk example well (Safford declining well, ACT_NOW). The legacy
column is a labelled in-script reproduction of 0.3.0 scoring (no
validation; safety_kappa defaulting to 1.0 when missing). Bars were
pre-registered before measuring: B1 legacy silently scores >=15/26;
B2 >=3 harmful (p_upper drop >=0.2 or a less protective gate);
B3 fixed refuses 26/26 by field name (schema+checksum, split printed);
B4 clean p/p_upper/gate identical; B5 sheet shows fingerprint + as_of.
Writes docs/artifact-integrity.json.
"""
import copy
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from birgate.allocate import gate_for  # noqa: E402
from birgate.cli import assess  # noqa: E402
from birgate.features import FEATURES, derive  # noqa: E402
from birgate.model import (ModelContractError, load_model,  # noqa: E402
                           model_fingerprint, predict_proba, safety_upper,
                           validate_model)

ROOT = os.path.join(os.path.dirname(__file__), "..")
GATE_RANK = {"ACT_NOW": 3, "PREPARE": 2, "WATCH": 1, "STABLE": 0}


def legacy_score(feats, model):
    """Labelled reproduction of 0.3.0 predict_proba + safety_upper."""
    score = model["init"]
    x = [float(feats[name]) for name in FEATURES]
    for stump in model["stumps"]:
        score += model["lr"] * (stump["left"] if x[stump["f"]] <= stump["thr"]
                                else stump["right"])
    a, b = model["platt"]["a"], model["platt"]["b"]
    z = a * score + b
    p = 1.0 / (1.0 + math.exp(-max(-35.0, min(35.0, z))))
    kappa = float(model.get("safety_kappa", 1.0))  # 0.3.0 silent default
    pc = min(max(p, 1e-6), 1 - 1e-6)
    odds = kappa * pc / (1.0 - pc)
    return p, odds / (1.0 + odds)


def mutations(model):
    def mut(name, fn):
        m = copy.deepcopy(model)
        fn(m)
        return name, m
    return [
        mut("init_minus20", lambda m: m.update(init=-20.0)),
        mut("init_nan", lambda m: m.update(init=float("nan"))),
        mut("init_string", lambda m: m.update(init="-1.5")),
        mut("lr_negative", lambda m: m.update(lr=-0.06)),
        mut("lr_zero", lambda m: m.update(lr=0.0)),
        mut("lr_missing", lambda m: m.pop("lr")),
        mut("stumps_empty", lambda m: m.update(stumps=[])),
        mut("stumps_not_list", lambda m: m.update(stumps={})),
        mut("stump_f_out_of_range", lambda m: m["stumps"][0].update(f=99)),
        mut("stump_thr_nan", lambda m: m["stumps"][0].update(thr=float("nan"))),
        mut("stumps_left_right_swapped",
            lambda m: [s.update(left=s["right"], right=s["left"]) for s in m["stumps"]]),
        mut("platt_a_negated", lambda m: m["platt"].update(a=-m["platt"]["a"])),
        mut("platt_a_zero", lambda m: m["platt"].update(a=0.0)),
        mut("platt_b_missing", lambda m: m["platt"].pop("b")),
        mut("platt_missing", lambda m: m.pop("platt")),
        mut("kappa_missing", lambda m: m.pop("safety_kappa")),
        mut("kappa_below_1", lambda m: m.update(safety_kappa=0.5)),
        mut("kappa_nan", lambda m: m.update(safety_kappa=float("nan"))),
        mut("kappa_string", lambda m: m.update(safety_kappa="1.65")),
        mut("features_reversed", lambda m: m.update(features=list(reversed(m["features"])))),
        mut("features_missing", lambda m: m.pop("features")),
        mut("regional_missing", lambda m: m.pop("regional_slope_m_yr")),
        mut("regional_negative_large", lambda m: m.update(regional_slope_m_yr=-5.0)),
        mut("trained_on_missing", lambda m: m.pop("trained_on")),
        mut("unknown_key", lambda m: m.update(surprise=1)),
        mut("sha256_tampered", lambda m: m.update(sha256="0" * 64)),
    ]


def main():
    model = load_model()
    payload = json.load(open(os.path.join(ROOT, "examples/southwest-wells.json")))
    result = assess(payload)
    well = max((w for w in result["wells"] if w["gate"] != "MEASURE_FIRST"),
               key=lambda w: w["p_upper"])
    feats = well["features"]
    clean_p, clean_upper = predict_proba(feats, model), safety_upper(
        predict_proba(feats, model), model)
    clean_gate = gate_for(clean_upper)

    rows, legacy_scored, harmful, schema_refused, checksum_refused = [], 0, 0, 0, 0
    for name, m in mutations(model):
        row = {"mutation": name}
        try:
            lp, lu = legacy_score(feats, m)
            row["legacy"] = {"p": lp, "p_upper": lu, "gate": gate_for(lu)
                             if math.isfinite(lu) else "NaN"}
            legacy_scored += 1
            if (not math.isfinite(lu) or clean_upper - lu >= 0.2
                    or GATE_RANK.get(row["legacy"]["gate"], -1) < GATE_RANK[clean_gate]):
                harmful += 1
                row["harmful"] = True
        except Exception as exc:  # unnamed crash in 0.3.0
            row["legacy"] = {"crash": f"{type(exc).__name__}: {exc}"}
        try:
            validate_model(m, check_checksum=False)
            schema_ok = True
        except ModelContractError:
            schema_ok = False
            schema_refused += 1
        try:
            validate_model(m)
            row["fixed"] = "ACCEPTED (BUG)"
        except ModelContractError as exc:
            row["fixed"] = f"refused: {exc}"
            if schema_ok:
                checksum_refused += 1
        rows.append(row)

    from birgate.report import render
    sheet = render(result)
    out = {
        "version": "0.4.0",
        "example_well": well["name"], "as_of": result["as_of"],
        "model_fingerprint": model_fingerprint(model),
        "clean": {"p": clean_p, "p_upper": clean_upper, "gate": clean_gate},
        "mutations": len(rows),
        "legacy_silently_scored": legacy_scored,
        "legacy_unnamed_crashes": len(rows) - legacy_scored,
        "legacy_harmful": harmful,
        "fixed_schema_refused": schema_refused,
        "fixed_checksum_refused": checksum_refused,
        "fixed_refused_total": schema_refused + checksum_refused,
        "sheet_shows_fingerprint_and_date": (
            model_fingerprint(model) in sheet and result["as_of"] in sheet),
        "bars": {
            "B1_legacy_scores>=15": legacy_scored >= 15,
            "B2_harmful>=3": harmful >= 3,
            "B3_fixed_refuses_26/26": schema_refused + checksum_refused == len(rows),
            "B4_clean_identical": abs(clean_p - well["p_cross"]) < 1e-12
            and abs(clean_upper - well["p_upper"]) < 1e-12,
            "B5_sheet_fingerprint_date": model_fingerprint(model) in sheet
            and result["as_of"] in sheet,
        },
        "rows": rows,
        "note": "Legacy column is a labelled reproduction of 0.3.0 scoring. "
                "Headline AUC/backtest unchanged, declared not re-run.",
    }
    with open(os.path.join(ROOT, "docs/artifact-integrity.json"), "w") as fh:
        json.dump(out, fh, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=2))
    for r in rows:
        print(r["mutation"], "| legacy:", r["legacy"], "| fixed:", r["fixed"][:80])


if __name__ == "__main__":
    main()
