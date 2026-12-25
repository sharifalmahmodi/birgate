"""Human-readable report: English summary + Arabic well sheet."""
from .allocate import GATE_AR


def render(result):
    lines = []
    lines.append("BirGate — well-drying gate & crew allocation (NAWBA)")
    lines.append("=" * 64)
    lines.append(f"Decision date (as_of): {result.get('as_of', 'not supplied')}   "
                 f"model fingerprint: {result.get('model_fingerprint', 'unknown')}")
    lines.append("Valid only for the decision date above; re-run with fresh "
                 "readings instead of reusing an old sheet.")
    lines.append(f"Wells judged: {len(result['wells'])}   "
                 f"crews: {result['crews']}   horizon: {result['horizon_days']} days")
    lines.append("")
    lines.append("Wells (gate uses safety-upper probability of crossing the "
                 "critical depth within 180 days):")
    for w in sorted(result["wells"], key=lambda s: -s["p_upper"]):
        if w["gate"] == "MEASURE_FIRST":
            lines.append(f"  {w['name']:<22} {w['district']:<16} MEASURE_FIRST "
                         f"({w.get('reason', 'insufficient readings')})")
            continue
        done = (f"crew done day {w['done_day']:.0f}" if w["done_day"] is not None
                else "not scheduled in horizon")
        lines.append(
            f"  {w['name']:<22} {w['district']:<16} depth {w['depth_now_m']:.1f}m "
            f"crit {w['critical_m']:.1f}m  last read {w.get('reading_age_days', 0)}d ago  p={w['p_cross']:.0%} "
            f"(upper {w['p_upper']:.0%})  ~{w['days_to_critical']:.0f}d to critical  "
            f"{w['gate']:<10} {done}")
    lines.append("")
    lines.append("Crew schedule (NAWBA):")
    if result["schedule"]:
        for s in result["schedule"]:
            lines.append(f"  Day {s['day']:.0f}: {s['well']} ({s['district']}, "
                         f"{s['gate']}) done day {s['done_day']:.0f}")
    else:
        lines.append("  (no ACT_NOW/PREPARE wells — monitor and re-measure)")
    lines.append("")
    lines.append("Arabic well sheet / ورقة الآبار:")
    for w in sorted(result["wells"], key=lambda s: -s["p_upper"]):
        lines.append(f"  {w['name']} ({w['district']}): {GATE_AR[w['gate']]}")
    lines.append("تنبيه: هذه الأداة دعم قرار لا بديل عن مهندس مياه. "
                 "البئر الذي جفّ فعلًا يحتاج نقل مياه فوريًا مهما قال النموذج.")
    lines.append("Note: decision support only — never a substitute for a water "
                 "engineer. A well that is already dry needs trucking now, "
                 "whatever the model says.")
    return "\n".join(lines)
