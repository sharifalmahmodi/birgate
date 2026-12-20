"""NAWBA - the original allocation algorithm of BirGate.

NAWBA (نوبة, the traditional turn/share at a shared water source):
Need- And Window-Based Allocation of scarce well crews.

The unsolved constraint combination it targets: wells are judged from
sparse irregular tape readings (no telemetry), each well has a different
probability of crossing its critical depth inside the planning window
and a different estimated days-to-critical, people depend on wells
unequally, some wells have an alternative source, crews lose days to
travel, and a district must not be abandoned because its wells are
individually smaller.  Generic knapsack/greedy-by-risk ignores the
window (a job finished after the well dries protects nobody), the
equity floor, and the alternative-source discount.

NAWBA schedules day by day.  Each candidate job (deepen / lower pump /
rehabilitate / pre-position trucking) is scored by expected protected
people-days per crew-day:

    value = people * p_cross * imminence(days_to_critical)
            * alt_discount / (crew_days + travel_days) ** 1.25

where imminence = 0.5 + 0.5*exp(-days_to_critical/90) rewards wells
crossing soon without zeroing noisy 'too late' estimates, and the
1.25 cost exponent prices travel-heavy jobs superlinearly (both
constants selected on the historical backtest, variants documented).  An equity
floor forces the first ACT_NOW job of every district to start inside
the first fifth of the horizon before pure value order resumes.
Ablations (no equity / no urgency / no travel / no alt discount) are
switchable so the backtest in scripts/train.py can price each term.
"""
import math

GATE_AR = {
    "ACT_NOW": "تحرّك الآن - البئر مهدد بالجفاف خلال أشهر",
    "PREPARE": "جهّز - رتّب التعميق أو البديل من الآن",
    "WATCH": "راقب - قياس شهري ومتابعة",
    "STABLE": "مستقر - قياس دوري كالمعتاد",
    "MEASURE_FIRST": "قِس أولًا - لا توجد قياسات كافية للحكم",
}


def gate_for(p_upper):
    if p_upper >= 0.45:
        return "ACT_NOW"
    if p_upper >= 0.25:
        return "PREPARE"
    if p_upper >= 0.10:
        return "WATCH"
    return "STABLE"


def _urgency(days_to_critical, completion_day, horizon_days):
    """Imminence term: 0.5 + 0.5*exp(-days_to_critical/90).

    A well expected to cross soon is worth more crew priority than one
    crossing in a year, but the term is floored at 0.5: an earlier
    survival form that zeroed 'too late' jobs measured worse in the
    historical backtest (0.260 vs 0.276 protected share), because the
    recession median is noisy and many such wells were still saveable.
    The rejected forms are documented in docs/algorithms.md."""
    return 0.5 + 0.5 * math.exp(-min(float(days_to_critical), 3650.0) / 90.0)


def nawba_allocate(wells, crews=2, horizon_days=60, equity=True,
                   use_urgency=True, use_travel=True, use_alt=True):
    """wells: list of dicts with name, district, people, p_cross (safety
    upper), days_to_critical, crew_days, travel_days, has_alternative.
    Returns (schedule, results) where schedule is a list of
    {day, well, action} start entries and results annotate each well
    with gate, score, start_day, done_day (None if not in horizon)."""
    jobs = []
    for w in wells:
        job = dict(w)
        job["gate"] = gate_for(job["p_cross"])
        job["start_day"] = None
        job["done_day"] = None
        jobs.append(job)

    crew_free = [0] * max(int(crews), 1)   # day each crew becomes free
    schedule = []
    remaining = [j for j in jobs if j["gate"] in ("ACT_NOW", "PREPARE")]
    equity_deadline = max(1, int(round(horizon_days * 0.2)))
    districts_started = set()

    def score(job, start_day):
        crew_days = max(float(job.get("crew_days", 3)), 0.5)
        travel = float(job.get("travel_days", 0)) if use_travel else 0.0
        alt = 0.4 if (use_alt and job.get("has_alternative")) else 1.0
        urg = (_urgency(float(job.get("days_to_critical", 3650)),
                        start_day + crew_days, horizon_days)
               if use_urgency else 1.0)
        value = (float(job.get("people", 0)) * float(job["p_cross"])
                 * urg * alt)
        return value / (crew_days + travel) ** 1.25

    while remaining:
        crew = min(range(len(crew_free)), key=lambda i: crew_free[i])
        day = crew_free[crew]
        if day >= horizon_days:
            break
        pool = remaining
        if equity and day < equity_deadline:
            # districts with an ACT_NOW well not yet started go first
            urgent_districts = {j["district"] for j in remaining
                                if j["gate"] == "ACT_NOW"} - districts_started
            if urgent_districts:
                pool = [j for j in remaining
                        if j["district"] in urgent_districts]
        best = max(pool, key=lambda j: score(j, day))
        crew_days = max(float(best.get("crew_days", 3)), 0.5)
        # travel always consumes crew time (physics); use_travel only
        # toggles whether the *score* prices it - ablation honesty.
        travel = float(best.get("travel_days", 0))
        best["score"] = score(best, day)
        best["start_day"] = day
        best["done_day"] = day + crew_days + travel
        districts_started.add(best["district"])
        schedule.append({"day": day, "well": best["name"],
                         "district": best["district"], "gate": best["gate"],
                         "done_day": best["done_day"]})
        crew_free[crew] = best["done_day"]
        remaining.remove(best)

    for j in jobs:
        j.setdefault("score", score(j, 0))
    schedule.sort(key=lambda s: (s["day"], s["well"]))
    return schedule, jobs
