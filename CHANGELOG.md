# Changelog

## 0.2.0 — 2026-12-24
- Staleness refusal: `as_of` decision date (payload field, `--as-of`, else
  today). A well whose last reading is >180 days before `as_of` — past the
  model's own horizon — returns MEASURE_FIRST with an explicit stale
  reason instead of a gate computed as if the old reading were today.
  Measured on 966/958 real USGS wells at 180/365-day decision ages: the
  0.1.0 gate said STABLE/WATCH for 6.8%/7.3% of wells that then crossed
  critical, sat below the fresh-data gate for 18.5%/19.4%, and overstated
  days-to-critical by 160/289 days on average (`scripts/staleness_benchmark.py`,
  `docs/staleness.json`; bars pre-registered before measuring).
- Within the window, days-to-critical and forecast extras are aged to
  `as_of`; readings after `as_of` are truncated (backtest semantics);
  report shows reading age. Model, NAWBA and headline metrics unchanged.

## 0.1.0 — 2026-12-20
- First release. Crossing-probability model (GB stumps from scratch)
  trained on 1,609 USGS Southwest wells / 31,477 samples; grouped
  leave-well-out AUC 0.883, temporal holdout 0.898.
- Adapted Maillet recession (Huber + EB shrinkage + asymmetric blend),
  before/after measured.
- NAWBA allocation algorithm (original) with equity floor; historical
  policy backtest vs five coordinator-plausible orders.
- Arabic well sheet, MEASURE_FIRST refusal, GitHub Action, CI matrix.
