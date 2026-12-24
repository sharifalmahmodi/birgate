# Benchmarks (all numbers from docs/evaluation.json, reproducible)

Data: USGS Water Data OGC API, field measurements parameter 72019
(depth to water, ft→m), bbox arid US Southwest (-117..-103, 31..38),
1995–2026: 355,362 readings → 1,609 wells with ≥40 readings over
≥10 years (203,642 readings; median gap 36 days). Decision samples:
31,477 (≥12 prior readings, ≥4 yr history, not already critical,
sampled ≥150 days apart per well); prevalence 18.0%.

## Grouped 5-fold leave-well-out
| Model | AUC | AP | Brier |
|---|---:|---:|---:|
| GB stumps (shipped) | 0.883 | 0.633 | 0.097 |
| Logistic (from scratch) | 0.854 | 0.555 | 0.107 |
| Margin-only | 0.732 | 0.414 | 0.172 |
| Climatology | 0.500 | 0.212 | 0.148 |

Temporal holdout (train ≤2017, test ≥2018, n=7,199): AUC 0.898,
AP 0.596, Brier 0.092.

## Calibration (out-of-fold)
| Bin | n | Predicted | Realised |
|---|---:|---:|---:|
| 0.0–0.1 | 17,802 | 0.031 | 0.030 |
| 0.1–0.2 | 4,188 | 0.144 | 0.150 |
| 0.2–0.3 | 2,448 | 0.246 | 0.282 |
| 0.3–0.4 | 1,709 | 0.347 | 0.333 |
| 0.4–0.5 | 1,328 | 0.450 | 0.441 |
| 0.5–0.6 | 1,207 | 0.550 | 0.562 |
| 0.6–0.7 | 1,121 | 0.649 | 0.625 |
| 0.7–0.8 | 938 | 0.748 | 0.703 |
| 0.8–0.9 | 642 | 0.843 | 0.849 |
| 0.9–1.0 | 94 | 0.919 | 0.968 |

Safety κ=1.65: wells cleared at upper bound <0.10 are 47.8% of
samples and realised 1.97% crossings (declared tolerance 2%).

## Adapted recession before/after
180-day depth MAE: persistence 1.473 m, plain Maillet OLS 1.302 m,
adapted **1.271 m**. Crossing AUC: margin 0.732, plain 0.778,
adapted **0.785**.

## Feature-group ablations (fold 0)
| Features | AUC | AP |
|---|---:|---:|
| All | 0.888 | 0.646 |
| No recession forecast | 0.885 | 0.639 |
| No slopes | 0.882 | 0.627 |
| No season | 0.882 | 0.628 |
| Margin only | 0.818 | 0.485 |

## NAWBA policy backtest
48 quarterly snapshots 2012–2023; crews = wells/120, horizon 60 days,
crew-days from depth, travel from real coordinates (depot = snapshot
median, 120 km/day), equal people per well (disclosed). Metric:
share of 4,058 realised crossings completed before crossing day;
worst-district share over districts with ≥30 crossings.

| Strategy | Protected | Worst district |
|---|---:|---:|
| **NAWBA** | **0.276** | **0.148** |
| NAWBA no equity | 0.283 | 0.115 |
| NAWBA no imminence | 0.275 | 0.148 |
| NAWBA no travel pricing | 0.256 | 0.088 |
| Nearest-first | 0.264 | 0.000 |
| Probability-only | 0.244 | 0.136 |
| Trend-first | 0.209 | 0.083 |
| Margin-first | 0.198 | 0.020 |
| Random | 0.197 | 0.066 |

0.3.0 equity-floor fix rerun on this same backtest (shipped model,
48 snapshots): NAWBA protected 0.2762 → **0.2765** (+1 of 4,058
crossings), worst district 0.148 unchanged; all other strategies
identical. The backtest sets equal people per well, so a PREPARE well
rarely outscores an ACT_NOW well there. With unequal people — the
deployment case — the 0.2.0 pool let a large PREPARE well consume a
district's equity slot: on 1,739 seeded district scenarios the bypass
share was 67.0% → 0.0% after the fix, first ACT_NOW after the day-12
deadline 72.3% → 17.8%, mean first ACT_NOW start 24.1 → 10.6 days
(`scripts/equity_floor_benchmark.py`, `docs/equity-floor.json`).

Reading honestly: travel pricing is NAWBA's largest measured term
(+0.020), imminence is small (+0.002), and the equity floor trades
0.007 total share for +0.033 worst-district share. Rejected urgency
forms measured 0.260 (survival) — see algorithms.md. NAWBA constants
(α=1.25, τ=90) were selected on this backtest from a small grid;
treat the margin over nearest-first as indicative, not definitive.
