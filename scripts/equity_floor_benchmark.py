"""Equity-floor integrity benchmark: 0.2.0 legacy pool vs 0.3.0.

0.2.0 admitted any ACT_NOW/PREPARE job from a district that had an
unstarted ACT_NOW well into the equity pool, and marked the district
"started" when any job began — so a large PREPARE well could consume
the district's equity slot while its ACT_NOW well waited. 0.3.0 admits
only the ACT_NOW wells themselves and marks a district started only
when ACT_NOW work begins. Impossible allocation inputs are refused by
name instead of clamped/accepted.

Scenarios are seeded and disclosed (synthetic district mixes in
realistic ranges); the real-data policy backtest rerun is reported in
docs/benchmarks.md. Writes docs/equity-floor.json.
"""
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from birgate.allocate import (AllocationInputError, gate_for,  # noqa: E402
                              nawba_allocate)


def legacy_allocate(wells, crews=2, horizon_days=60):
    """Verbatim 0.2.0 allocation logic (equity pool + no validation)."""
    jobs = []
    for w in wells:
        job = dict(w)
        job["gate"] = gate_for(job["p_cross"])
        job["start_day"] = None
        job["done_day"] = None
        jobs.append(job)
    crew_free = [0] * max(int(crews), 1)
    schedule = []
    remaining = [j for j in jobs if j["gate"] in ("ACT_NOW", "PREPARE")]
    equity_deadline = max(1, int(round(horizon_days * 0.2)))
    districts_started = set()

    def score(job):
        crew_days = max(float(job.get("crew_days", 3)), 0.5)
        travel = float(job.get("travel_days", 0))
        alt = 0.4 if job.get("has_alternative") else 1.0
        urg = 0.5 + 0.5 * math.exp(
            -min(float(job.get("days_to_critical", 3650)), 3650.0) / 90.0)
        return (float(job.get("people", 0)) * float(job["p_cross"])
                * urg * alt) / (crew_days + travel) ** 1.25

    while remaining:
        crew = min(range(len(crew_free)), key=lambda i: crew_free[i])
        day = crew_free[crew]
        if day >= horizon_days:
            break
        pool = remaining
        if day < equity_deadline:
            urgent = {j["district"] for j in remaining
                      if j["gate"] == "ACT_NOW"} - districts_started
            if urgent:
                pool = [j for j in remaining if j["district"] in urgent]
        best = max(pool, key=score)
        crew_days = max(float(best.get("crew_days", 3)), 0.5)
        travel = float(best.get("travel_days", 0))
        best["score"] = score(best)
        best["start_day"] = day
        best["done_day"] = day + crew_days + travel
        districts_started.add(best["district"])
        schedule.append({"day": day, "well": best["name"],
                         "district": best["district"], "gate": best["gate"],
                         "done_day": best["done_day"]})
        crew_free[crew] = best["done_day"]
        remaining.remove(best)
    schedule.sort(key=lambda s: (s["day"], s["well"]))
    return schedule, jobs


def scenarios(n=400, seed=20261224):
    rng = random.Random(seed)
    for s in range(n):
        wells = []
        for d in range(rng.randint(3, 6)):
            wells.append({
                "name": f"D{d}-urgent", "district": f"D{d}",
                "people": rng.randint(100, 900),
                "p_cross": rng.uniform(0.45, 0.95),
                "days_to_critical": rng.uniform(20, 150),
                "crew_days": rng.uniform(2, 8),
                "travel_days": rng.uniform(0, 2),
                "has_alternative": rng.random() < 0.2})
            for k in range(rng.randint(0, 3)):
                wells.append({
                    "name": f"D{d}-prepare{k}", "district": f"D{d}",
                    "people": rng.randint(500, 20000),
                    "p_cross": rng.uniform(0.25, 0.44),
                    "days_to_critical": rng.uniform(60, 300),
                    "crew_days": rng.uniform(1, 5),
                    "travel_days": rng.uniform(0, 2),
                    "has_alternative": rng.random() < 0.2})
        yield wells, rng.randint(1, 2)


def measure(allocate):
    districts = bypass = late = 0
    first_actnow_starts = []
    for wells, crews in scenarios():
        schedule, _ = allocate([dict(w) for w in wells], crews=crews,
                               horizon_days=60)
        by_district = {}
        for entry in schedule:
            by_district.setdefault(entry["district"], []).append(entry)
        for district, entries in by_district.items():
            districts += 1
            first = entries[0]
            actnow = [e for e in entries if e["gate"] == "ACT_NOW"]
            # Bypass = a PREPARE job starts inside the equity window
            # (day < 12) in a district whose ACT_NOW work has not begun.
            # A PREPARE-first district after the window is crew capacity,
            # not a floor bypass, and is not counted.
            if (first["gate"] == "PREPARE" and first["day"] < 12
                    and actnow and actnow[0]["day"] > first["day"]):
                bypass += 1
            if actnow:
                first_actnow_starts.append(actnow[0]["day"])
                if actnow[0]["day"] > 12:
                    late += 1
    return {
        "district_scenarios": districts,
        "equity_bypass_share": round(bypass / districts, 4),
        "first_actnow_after_deadline_share": round(
            late / max(len(first_actnow_starts), 1), 4),
        "mean_first_actnow_start_day": round(
            sum(first_actnow_starts) / len(first_actnow_starts), 2),
    }


def invalid_grid():
    base = {"name": "X", "district": "A", "people": 100, "p_cross": 0.9,
            "days_to_critical": 30, "crew_days": 3, "travel_days": 0}
    cases = []
    for field, value in [("people", -500), ("people", float("nan")),
                         ("p_cross", 1.5), ("p_cross", -0.1),
                         ("p_cross", float("nan")),
                         ("crew_days", 0), ("crew_days", -2),
                         ("travel_days", -10), ("travel_days", float("inf")),
                         ("days_to_critical", -5), ("name", ""),
                         ("district", "")]:
        cases.append((f"{field}={value}", [{**base, field: value}], {}))
    cases.append(("crews=0", [dict(base)], {"crews": 0}))
    cases.append(("horizon=-5", [dict(base)], {"horizon_days": -5}))
    legacy_accepted = fixed_refused = 0
    for _label, wells, kw in cases:
        try:
            legacy_allocate([dict(w) for w in wells], **kw)
            legacy_accepted += 1
        except Exception:
            pass
        try:
            nawba_allocate([dict(w) for w in wells], **kw)
        except AllocationInputError:
            fixed_refused += 1
    return {"cases": len(cases), "legacy_accepted": legacy_accepted,
            "fixed_refused": fixed_refused}


def main():
    out = {
        "note": "Seeded synthetic district scenarios (disclosed); legacy "
                "= verbatim 0.2.0 logic in this script.",
        "legacy_0_2_0": measure(legacy_allocate),
        "fixed_0_3_0": measure(nawba_allocate),
        "invalid_inputs": invalid_grid(),
    }
    root = os.path.join(os.path.dirname(__file__), "..")
    with open(os.path.join(root, "docs", "equity-floor.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
