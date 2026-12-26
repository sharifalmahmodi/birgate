"""Well-input contract benchmark (0.5.0).

One-field corruptions of the real example payload
(examples/southwest-wells.json; Safford declining well ACT_NOW,
p_upper 0.661). The legacy column is a labelled in-script
reproduction of the 0.4.0 assess() path (payload trusted, district
default "-", has_alternative coerced with bool(), dates truncated to
10 chars); it was also measured live on unmodified 0.4.0 before the
fix and matched. Bars pre-registered before measuring
(docs/well-input.json): B1 legacy harmful silent scoring >= 5;
B2 legacy unnamed crashes >= 3; B3 fixed refuses every corruption by
field name; B4 clean payload identical; B5 genuine insufficient /
stale wells still MEASURE_FIRST, not refused.
Writes docs/well-input.json.
"""
import copy
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from birgate.allocate import nawba_allocate  # noqa: E402
from birgate.cli import assess  # noqa: E402
from birgate.contracts import WellContractError  # noqa: E402
from birgate.features import derive  # noqa: E402
from birgate.model import load_model, predict_proba, safety_upper  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def legacy_assess(payload):
    """Labelled reproduction of 0.4.0 assess() (no payload contract)."""
    as_of = payload.get("as_of")
    as_of = (datetime.date.fromisoformat(str(as_of)[:10]) if as_of
             else datetime.date.today())
    model = load_model()
    regional = float(model["regional_slope_m_yr"])
    judged, unjudged = [], []
    for w in payload.get("wells", []):
        base = {"name": w["name"], "district": w.get("district", "-"),
                "people": w.get("people", 0),
                "crew_days": w.get("crew_days", 3),
                "travel_days": w.get("travel_days", 0),
                "has_alternative": bool(w.get("has_alternative", False))}
        try:
            feats, extras = derive(w["readings"],
                                   float(w["critical_depth_m"]),
                                   regional_slope=regional, as_of=as_of)
        except (ValueError, KeyError) as exc:
            unjudged.append({**base, "gate": "MEASURE_FIRST",
                             "p_upper": 0.0, "done_day": None,
                             "reason": str(exc)})
            continue
        p = predict_proba(feats, model)
        judged.append({**base, "p_upper": safety_upper(p, model),
                       "days_to_critical": extras["days_to_critical"]})
    schedule, allocated = nawba_allocate(
        [{**j, "p_cross": j["p_upper"]} for j in judged],
        crews=payload.get("crews", 2),
        horizon_days=payload.get("horizon_days", 60))
    wells = [{**j, "gate": a["gate"], "score": a["score"],
              "done_day": a["done_day"]}
             for j, a in zip(judged, allocated)] + unjudged
    return {"wells": wells, "schedule": schedule,
            "horizon_days": payload.get("horizon_days", 60)}


def fingerprint(result):
    return ([(str(w["name"]), w["gate"], round(w.get("p_upper", 0), 4),
              w.get("done_day"), str(w.get("people")), str(w["district"]),
              round(w["score"], 3) if w.get("score") is not None else None)
             for w in result["wells"]],
            str(result.get("horizon_days")))


def corruptions():
    W = lambda p: p["wells"][0]  # noqa: E731
    last = lambda p: W(p)["readings"][-1]  # noqa: E731
    cases = [
        ("wells_missing", lambda p: p.pop("wells")),
        ("wells_dict", lambda p: p.update(wells={"a": 1})),
        ("wells_empty", lambda p: p.update(wells=[])),
        ("well_not_dict", lambda p: p["wells"].__setitem__(0, "Safford")),
        ("name_missing", lambda p: W(p).pop("name")),
        ("name_number", lambda p: W(p).update(name=42)),
        ("district_missing", lambda p: W(p).pop("district")),
        ("district_number", lambda p: W(p).update(district=7)),
        ("people_string", lambda p: W(p).update(people="2400")),
        ("people_bool", lambda p: W(p).update(people=True)),
        ("people_fractional", lambda p: W(p).update(people=2400.7)),
        ("people_missing", lambda p: W(p).pop("people")),
        ("crew_days_string", lambda p: W(p).update(crew_days="6")),
        ("crew_days_bool", lambda p: W(p).update(crew_days=True)),
        ("travel_string", lambda p: W(p).update(travel_days="1")),
        ("has_alternative_false_string",
         lambda p: W(p).update(has_alternative="false")),
        ("has_alternative_1", lambda p: W(p).update(has_alternative=1)),
        ("critical_string", lambda p: W(p).update(critical_depth_m="340.19")),
        ("critical_bool", lambda p: W(p).update(critical_depth_m=True)),
        ("critical_negative", lambda p: W(p).update(critical_depth_m=-340.19)),
        ("critical_huge", lambda p: W(p).update(critical_depth_m=99999)),
        ("critical_missing", lambda p: W(p).pop("critical_depth_m")),
        ("readings_missing", lambda p: W(p).pop("readings")),
        ("readings_string", lambda p: W(p).update(readings="many")),
        ("depth_negative_last",
         lambda p: W(p)["readings"].__setitem__(-1, [last(p)[0], -338.691])),
        ("depth_huge_last",
         lambda p: W(p)["readings"].__setitem__(-1, [last(p)[0], 9999])),
        ("depth_bool_last",
         lambda p: W(p)["readings"].__setitem__(-1, [last(p)[0], True])),
        ("depth_string_last",
         lambda p: W(p)["readings"].__setitem__(-1, [last(p)[0], "338.691"])),
        ("depth_nan_last",
         lambda p: W(p)["readings"].__setitem__(-1,
                                                 [last(p)[0], float("nan")])),
        ("date_garbage_last",
         lambda p: W(p)["readings"].__setitem__(-1, ["not-a-date", 338.691])),
        ("date_year_9999_last",
         lambda p: W(p)["readings"].__setitem__(-1, ["9999-01-01", 338.691])),
        ("date_datetime_last",
         lambda p: W(p)["readings"].__setitem__(
             -1, ["2025-12-26T23:59:00+03:00", 338.691])),
        ("reading_triple",
         lambda p: W(p)["readings"].__setitem__(-1,
                                                 ["2025-12-26", 338.691, "x"])),
        ("as_of_garbage", lambda p: p.update(as_of="next week")),
        ("as_of_number", lambda p: p.update(as_of=20251226)),
        ("crews_string", lambda p: p.update(crews="2")),
        ("horizon_string", lambda p: p.update(horizon_days="60")),
        ("horizon_bool", lambda p: p.update(horizon_days=True)),
    ]
    return cases


def main():
    clean = json.load(open(os.path.join(ROOT, "examples",
                                        "southwest-wells.json")))
    clean_fixed = assess(copy.deepcopy(clean))
    clean_legacy = legacy_assess(copy.deepcopy(clean))
    base = fingerprint(clean_legacy)
    rows, harmful, crashes, refused = [], 0, 0, 0
    for name, fn in corruptions():
        payload = copy.deepcopy(clean)
        fn(payload)
        try:
            legacy = legacy_assess(copy.deepcopy(payload))
            legacy_outcome = ("harmful_sheet"
                              if fingerprint(legacy) != base else "sheet")
            if legacy_outcome == "harmful_sheet":
                harmful += 1
        except Exception as exc:  # legacy unnamed / allocation crash
            legacy_outcome = f"crash:{type(exc).__name__}"
            crashes += 1
        try:
            assess(copy.deepcopy(payload))
            fixed_outcome = "SCORED"
        except WellContractError as exc:
            fixed_outcome = f"refused:{exc}"
            refused += 1
        rows.append({"case": name, "legacy_0_4_0": legacy_outcome,
                     "fixed_0_5_0": fixed_outcome})
        print(f"{name:32s} legacy={legacy_outcome:22s} fixed={fixed_outcome}")
    gates = {w["name"]: w["gate"] for w in clean_fixed["wells"]}
    measure_first = [n for n, g in gates.items() if g == "MEASURE_FIRST"]
    clean_same = fingerprint(clean_fixed) == base
    total = len(rows)
    print(f"\nlegacy harmful sheets {harmful}/{total}, crashes "
          f"{crashes}/{total}; fixed refused {refused}/{total}; "
          f"clean identical {clean_same}; MEASURE_FIRST preserved "
          f"{len(measure_first)} wells")
    assert harmful >= 5 and crashes >= 3, "bars B1/B2"
    assert refused == total, "bar B3"
    assert clean_same, "bar B4"
    assert len(measure_first) == 4, "bar B5"
    out = {"version": "0.5.0", "cases": total,
           "legacy_harmful_sheets": harmful, "legacy_crashes": crashes,
           "fixed_refused_by_name": refused, "clean_identical": clean_same,
           "measure_first_preserved": measure_first,
           "clean_safford": {"gate": gates["Safford declining well"],
                             "p_upper": round(clean_fixed["wells"][0]
                                              ["p_upper"], 4)},
           "residuals": ["readings after as_of truncated (backtest "
                         "semantics, 0.2.0)",
                         "unknown extra keys ignored (usgs_id)",
                         "duplicate-date readings kept",
                         "depth outside [0, 2000] m refused: artesian "
                         "above-surface readings are outside the model "
                         "training domain"],
           "rows": rows}
    with open(os.path.join(ROOT, "docs", "well-input.json"), "w") as fh:
        json.dump(out, fh, indent=2)
    print("wrote docs/well-input.json")


if __name__ == "__main__":
    main()
