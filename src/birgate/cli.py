"""CLI: birgate assess input.json [--json] [--no-safety]"""
import argparse
import json
import sys

from .allocate import nawba_allocate
from .features import derive
from .model import load_model, predict_proba, safety_upper
from .report import render


def assess(payload, use_safety=True):
    model = load_model()
    regional = float(model.get("regional_slope_m_yr", 0.02))
    judged, unjudged = [], []
    for w in payload.get("wells", []):
        base = {"name": w["name"], "district": w.get("district", "-"),
                "people": w.get("people", 0),
                "crew_days": w.get("crew_days", 3),
                "travel_days": w.get("travel_days", 0),
                "has_alternative": bool(w.get("has_alternative", False))}
        try:
            feats, extras = derive(w["readings"], float(w["critical_depth_m"]),
                                   regional_slope=regional)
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
                       "features": feats})
    alloc_input = [{**j, "p_cross": j["p_upper"]} for j in judged]
    schedule, allocated = nawba_allocate(
        alloc_input, crews=payload.get("crews", 2),
        horizon_days=payload.get("horizon_days", 60))
    by_name = {a["name"]: a for a in allocated}
    wells_out = []
    for j in judged:
        a = by_name[j["name"]]
        wells_out.append({**j, "gate": a["gate"], "score": a["score"],
                          "start_day": a["start_day"], "done_day": a["done_day"]})
    return {"crews": payload.get("crews", 2),
            "horizon_days": payload.get("horizon_days", 60),
            "wells": wells_out + unjudged, "schedule": schedule}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="birgate", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("assess", help="assess a set of wells from a JSON file")
    a.add_argument("input")
    a.add_argument("--json", action="store_true",
                   help="print JSON instead of the sheet")
    a.add_argument("--no-safety", action="store_true",
                   help="gate on raw probability instead of the safety upper bound")
    args = parser.parse_args(argv)
    with open(args.input, encoding="utf-8") as fh:
        payload = json.load(fh)
    result = assess(payload, use_safety=not args.no_safety)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
