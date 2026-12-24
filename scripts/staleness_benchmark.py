"""Staleness benchmark (0.2.0): what the 0.1.0 gate said when the last
tape reading was 180/365 days old at decision time, on real USGS wells.

For each well: truncate at the first reading with >=4y history whose
decision date (truncation + age) plus 180d is covered by later readings;
critical = 92nd percentile of prior depths (training proxy); depth below
critical at truncation. Old behaviour gates from the truncated history as
if it were today; truth is whether depth crossed critical in
(decision, decision+180]; fresh behaviour gates from readings up to the
decision date. Pre-registered bars (any trips -> fix): old STABLE/WATCH
but crossed >=2%, old gate below fresh >=5%, mean days-to-critical
overstatement >=90d. All tripped at both ages; 0.2.0 therefore refuses
(MEASURE_FIRST) when the last reading is >180 days before as_of.

Usage: python3 scripts/staleness_benchmark.py --workdir ../birgate-work
Writes docs/staleness.json. Standard library only.
"""
import argparse
import datetime
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from birgate.allocate import gate_for  # noqa: E402
from birgate.features import derive  # noqa: E402
from birgate.model import load_model, predict_proba, safety_upper  # noqa: E402

ORDER = {"STABLE": 0, "WATCH": 1, "PREPARE": 2, "ACT_NOW": 3}


def run(wells, model, age):
    reg = float(model.get("regional_slope_m_yr", 0.02))
    n = crossed = low_crossed = below_fresh = 0
    over = []
    for _wid, series in sorted(wells.items()):
        dates = [datetime.date.fromisoformat(t) for t, _ in series]
        depths = [x for _, x in series]
        for i in range(len(series)):
            if (dates[i] - dates[0]).days < 4 * 365:
                continue
            dec = dates[i] + datetime.timedelta(days=age)
            if dates[-1] < dec + datetime.timedelta(days=180):
                break
            prior = sorted(depths[:i + 1])
            crit = prior[int(0.92 * (len(prior) - 1))]
            if depths[i] >= crit:
                break
            win = [x for d, x in zip(dates, depths)
                   if dec < d <= dec + datetime.timedelta(days=180)]
            if not win:
                break
            try:
                feats, extras = derive(series[:i + 1], crit, regional_slope=reg)
            except ValueError:
                break
            gate_old = gate_for(safety_upper(predict_proba(feats, model), model))
            truth = max(win) >= crit
            fresh = [r for r, d in zip(series, dates) if d <= dec]
            try:
                ff, _ = derive(fresh, crit, regional_slope=reg)
                gate_fresh = gate_for(
                    safety_upper(predict_proba(ff, model), model))
            except ValueError:
                gate_fresh = None
            n += 1
            crossed += truth
            if gate_old in ("STABLE", "WATCH") and truth:
                low_crossed += 1
            if gate_fresh and ORDER[gate_old] < ORDER[gate_fresh]:
                below_fresh += 1
            if extras["days_to_critical"] < 3650:
                over.append(min(age, extras["days_to_critical"]))
            break
    return {"age_days": age, "n_wells": n,
            "crossed_share": round(crossed / n, 4),
            "old_stable_watch_but_crossed": low_crossed,
            "old_stable_watch_but_crossed_share": round(low_crossed / n, 4),
            "old_gate_below_fresh_share": round(below_fresh / n, 4),
            "mean_days_to_critical_overstatement": round(statistics.mean(over)),
            "finite_days_to_critical_n": len(over)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    args = ap.parse_args()
    wells = json.load(open(os.path.join(args.workdir, "data", "wells_good.json")))
    model = load_model()
    out = {"benchmark": "staleness of last tape reading at decision time",
           "data": "USGS field measurements, arid US Southwest (wells_good.json)",
           "bars": {"stable_watch_but_crossed_share>=": 0.02,
                    "old_gate_below_fresh_share>=": 0.05,
                    "mean_dtc_overstatement_days>=": 90},
           "results": [run(wells, model, age) for age in (180, 365)],
           "fix_0_2_0": "as_of decision date; last reading >180d before "
                        "as_of -> MEASURE_FIRST (stale), within window "
                        "days_to_critical/forecasts aged to as_of"}
    path = os.path.join(os.path.dirname(__file__), "..", "docs", "staleness.json")
    json.dump(out, open(path, "w"), indent=2)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
