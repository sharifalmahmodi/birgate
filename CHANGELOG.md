# Changelog

## 0.1.0 — 2026-12-20
- First release. Crossing-probability model (GB stumps from scratch)
  trained on 1,609 USGS Southwest wells / 31,477 samples; grouped
  leave-well-out AUC 0.883, temporal holdout 0.898.
- Adapted Maillet recession (Huber + EB shrinkage + asymmetric blend),
  before/after measured.
- NAWBA allocation algorithm (original) with equity floor; historical
  policy backtest vs five coordinator-plausible orders.
- Arabic well sheet, MEASURE_FIRST refusal, GitHub Action, CI matrix.
