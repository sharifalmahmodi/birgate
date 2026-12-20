# FAQ

**Is this validated for Yemen?** No — and the README says so. Training
wells are arid US Southwest aquifers with the same measurement regime
(tape, irregular). Yemeni deployment starts with local calibration on
20–30 wells with history, comparing predicted vs realised crossings
before any gate is trusted.

**Why is critical depth a percentile in training?** Pump intakes are
not in the USGS field-measurement record. The own-history 92nd
percentile proxies "pump set near the historical low". At deployment
you supply the real intake depth; the model consumes margin features,
so the definition transfers, but calibration should be rechecked.

**Why not deep learning / XGBoost?** 31k samples, 18 features, and a
requirement to run offline on any laptop with an auditable model file.
Histogram GB stumps from scratch reach AUC 0.883; the logistic
baseline (0.854) is printed so the margin is visible.

**What does MEASURE_FIRST mean operationally?** Send someone with a
tape monthly for a year. The tool refuses to invent a probability
from two readings — that refusal is a feature.

**Can it run in CI / a spreadsheet pipeline?** Yes: `action.yml`
(GitHub Action) and `--json` output.
