"""CLI: birgate assess input.json [--json] [--no-safety]"""
import argparse
import json
import sys

from .allocate import AllocationInputError, nawba_allocate
from .contracts import WellContractError, validate_payload
from .features import derive
from .model import (ModelContractError, load_model, model_fingerprint,
                    predict_proba, safety_upper)
from .report import render


def assess(payload, use_safety=True, as_of=None):
    # Whole-payload contract first (0.5.0): structural corruption is
    # refused by field name before any well is scored; genuine
    # insufficient/stale histories still return MEASURE_FIRST below.
    as_of = validate_payload(payload, as_of=as_of)
    model = load_model()
    regional = float(model["regional_slope_m_yr"])  # validated on load (0.4.0)
    judged, unjudged = [], []
    for w in payload.get("wells", []):
        base = {"name": w["name"], "district": w["district"],
                "people": int(w["people"]),
                "crew_days": w.get("crew_days", 3),
                "travel_days": w.get("travel_days", 0),
                "has_alternative": bool(w.get("has_alternative", False))}
        try:
            feats, extras = derive(w["readings"], float(w["critical_depth_m"]),
                                   regional_slope=regional, as_of=as_of)
        except (ValueError, KeyError) as exc:
            unjudged.append({**base, "gate": "MEASURE_FIRST", "p_cross": 0.0,
                             "p_upper": 0.0, "done_day": None,
                             "reason": str(exc)})
            continue
        p = predict_proba(feats, model)
        p_upper = safety_upper(p, model) if use_safety else p
        judged.append({**base, "p_cross": p, "p_upper": p_upper,
                       "days_to_critical": extras["days_to_critical"],
                       "depth_now_m": extras["depth_now_m"],
                       "critical_m": extras["critical_m"],
                       "forecast_180_m": extras["forecast_180_m"],
                       "recession_slope_m_yr": extras["recession_slope_m_yr"],
                       "last_reading": extras["last_reading"],
                       "reading_age_days": extras["reading_age_days"],
                       "features": feats})
    alloc_input = [{**j, "p_cross": j["p_upper"]} for j in judged]
    schedule, allocated = nawba_allocate(
        alloc_input, crews=payload.get("crews", 2),
        horizon_days=payload.get("horizon_days", 60))
    # Identity by position, not name: two wells may share a name across
    # districts (0.2.0 keyed by name and collapsed them into one result).
    wells_out = []
    for j, a in zip(judged, allocated):
        wells_out.append({**j, "gate": a["gate"], "score": a["score"],
                          "start_day": a["start_day"], "done_day": a["done_day"]})
    return {"as_of": as_of.isoformat(),
            "model_fingerprint": model_fingerprint(model),
            "crews": payload.get("crews", 2),
            "horizon_days": payload.get("horizon_days", 60),
            "wells": wells_out + unjudged, "schedule": schedule}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="birgate", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("assess", help="assess a set of wells from a JSON file")
    a.add_argument("input")
    a.add_argument("--json", action="store_true",
                   help="print JSON instead of the sheet")
    a.add_argument("--as-of", default=None,
                   help="decision date YYYY-MM-DD (default: payload as_of, "
                        "else today); wells last read >180 days before it "
                        "return MEASURE_FIRST")
    a.add_argument("--no-safety", action="store_true",
                   help="gate on raw probability instead of the safety upper bound")
    args = parser.parse_args(argv)
    try:
        with open(args.input, encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"birgate: cannot read input: {exc}", file=sys.stderr)
        return 2
    try:
        result = assess(payload, use_safety=not args.no_safety,
                        as_of=args.as_of)
    except WellContractError as exc:
        print(f"birgate: invalid well input: {exc}", file=sys.stderr)
        return 2
    except AllocationInputError as exc:
        print(f"birgate: invalid allocation input: {exc}", file=sys.stderr)
        return 2
    except ModelContractError as exc:
        print(f"birgate: invalid model artifact: {exc}", file=sys.stderr)
        return 3
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
