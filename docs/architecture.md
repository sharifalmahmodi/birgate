# Architecture

```
input JSON ──► cli.assess ──► features.derive (per well)
                                ├─ recession_fit (adapted Maillet)
                                └─ 18-feature vector
                            ──► model.predict_proba (GB stumps, JSON)
                            ──► model.safety_upper (κ odds inflation)
                            ──► allocate.nawba_allocate (gate + schedule)
                            ──► report.render (English + Arabic sheet)
```

- **Zero dependencies at runtime** (Python ≥3.9 stdlib). Training
  (`scripts/train.py`) uses numpy only and is not needed to run the gate.
- **Auditable model**: `src/birgate/data/model.json` contains every
  stump, the Platt coefficients, κ and the regional slope. No pickle,
  no opaque weights.
- **Feature parity**: the numpy sample builder in `train.py` mirrors
  `features.derive`; parity was verified to <1e-7 on random wells
  before training, so the shipped model sees the same features it was
  trained on.
- **Failure behaviour**: short histories return `MEASURE_FIRST` with a
  reason instead of a fabricated probability. Malformed wells raise
  `ValueError` with the well context in the CLI.
- **Determinism**: same input → same output; no clock, network or RNG
  at runtime.
