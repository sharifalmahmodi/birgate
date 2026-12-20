# CLI reference

```
birgate assess INPUT.json [--json] [--no-safety]
```

Input schema:

```json
{
  "crews": 2,
  "horizon_days": 60,
  "wells": [
    {"name": "Safford declining well", "district": "Graham",
     "people": 2400, "critical_depth_m": 340.2,
     "crew_days": 6, "travel_days": 1.0, "has_alternative": false,
     "readings": [["2008-02-01", 301.2], ["2008-05-01", 302.0]]}
  ]
}
```

- `readings`: [ISO date, depth-to-water in metres] pairs, any order;
  ≥6 readings spanning ≥1 year required, else `MEASURE_FIRST`.
- `critical_depth_m`: pump intake / minimum operating depth.
- `--json`: machine output (per-well p, upper bound, gate, schedule,
  features). `--no-safety`: gate on raw p instead of κ-inflated upper.

Gate thresholds on the safety-upper probability of crossing critical
within 180 days: ACT_NOW ≥0.45, PREPARE ≥0.25, WATCH ≥0.10, else
STABLE. Only ACT_NOW/PREPARE wells enter the NAWBA schedule.
