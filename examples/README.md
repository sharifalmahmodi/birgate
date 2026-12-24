# Examples

`southwest-wells.json` — six wells. Five are **real USGS wells**
(readings verbatim from the Water Data field-measurement record,
converted ft→m; `usgs_id` in the file): two declining Safford, Arizona
wells, Barstow and Rio Grande mid-trend wells, and a stable border
well. `people`, `district`, `crew_days` and `travel_days` are
**illustrative** operational inputs, and `critical_depth_m` is set
near each well's recent depths to exercise every gate. The sixth well
is a two-reading village well demonstrating `MEASURE_FIRST`.

The payload pins `as_of: 2025-12-26`; since 0.2.0 the Barstow, Rio
Grande and border wells — last read 268/473/616 days before that date —
return `MEASURE_FIRST` (stale) instead of a gate, which is the honest
answer for a tape programme that has not visited in a year.
