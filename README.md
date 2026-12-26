# BirGate — well-drying gate & crew allocation for sparse well networks

**When a well is going dry, the scarce resource is not a probability
map. It is crew-days before the pump sucks air — and which village
gets the crew first.**

BirGate is an offline, zero-dependency tool for water authorities,
NGOs and municipalities that monitor wells the way most of the arid
world actually does: a steel tape, irregular visits, a notebook. Given
each well's reading history and its critical depth (pump intake), it
estimates the probability the water table crosses critical **within
180 days**, converts it into a gate (`ACT_NOW / PREPARE / WATCH /
STABLE / MEASURE_FIRST`), allocates scarce deepening/rehabilitation
crew-days across districts with the original **NAWBA** algorithm, and
prints an Arabic well sheet (ورقة الآبار) a coordinator can read aloud.

![Real CLI output on real USGS Southwest wells](docs/screenshots/01-cli-assess.png)

## Why this problem

Groundwater supplies about half of global drinking water. In Yemen —
the context this tool was designed for — 14.5–17 million people lack
safe water (UNDP/Oxfam), the Sanaa basin water table falls 6–8 m/yr
with ~13,000 wells drawing on it, and 45,000–70,000 mostly unregulated
wells operate nationally (FAO/ReliefWeb). The same pattern — falling
tables, tape readings, too few crews — repeats across the Arab world,
the Sahel, South Asia and the US Southwest. Existing tools assume
telemetry (France AutoML classification), a calibrated numerical model
(MODFLOW), or stop at a probability (USGS logistic threshold
forecasts). None allocates the crew. See `docs/prior-art-and-market.md`.

## Measured results (not promises)

Validated on **1,609 real wells** (203,642 tape readings, USGS Water
Data field measurements, arid US Southwest), **31,477 decision
samples**, grouped 5-fold leave-well-out — every sample of a well
stays in one fold. Critical depth in training is the 92nd percentile
of the well's own prior depths (pump set near the historical low);
prevalence of crossing within 180 days is 18.0%.

| Model | AUC | AP | Brier |
|---|---:|---:|---:|
| **BirGate GB stumps (shipped)** | **0.883** | **0.633** | **0.097** |
| Logistic regression (from scratch) | 0.854 | 0.555 | 0.107 |
| Margin-only heuristic | 0.732 | 0.414 | 0.172 |
| Climatology | 0.500 | 0.212 | 0.148 |

Temporal holdout (train ≤2017, test ≥2018): AUC **0.898**. Calibration
is close (predicted 0.031 → realised 0.030 in the lowest bin; full
table in `docs/benchmarks.md`). The safety odds-inflation κ=1.65 is
calibrated so wells the gate clears (upper bound <10%) realised a
crossing at most 2% of the time on held-out wells (measured 1.97%,
48% of samples cleared).

**Adapted known algorithm:** Maillet-style linear-reservoir recession
(trend + annual harmonic) adapted to sparse tape data — Huber IRLS so
one bad reading cannot tilt the trend, empirical-Bayes shrinkage of
the trend toward the regional median for short records, and an
asymmetric blend that follows recent acceleration. Before/after on
the same held-out samples: 180-day depth MAE **1.302 → 1.271 m**
(persistence 1.473), crossing AUC **0.778 → 0.785**. Variants that
measured worse are documented, not hidden (`docs/algorithms.md`).

**Original algorithm — NAWBA** (نوبة, the traditional turn at a shared
water source; Need- And Window-Based Allocation), by Sharif Ahmed
Mohammed Musaed AL-MAHMODI: day-by-day crew allocation scoring
`people × p_cross × imminence(days-to-critical) × alt-discount /
(crew+travel)^1.25`, subject to an equity floor that starts every
district with an ACT_NOW well inside the first fifth of the horizon.
Backtested on 48 quarterly historical snapshots (2012–2023, 4,058
realised crossings; share completed before the crossing day):
**NAWBA 0.276** vs probability-only 0.244, nearest-first
0.264, margin-first 0.198, trend-first 0.209, random
0.197. Ablations are printed honestly in `docs/benchmarks.md` —
the equity floor costs a little total share and buys worst-district
coverage; that trade is declared, not buried.

![Measured skill and calibration](docs/screenshots/02-measured-skill.png)
![NAWBA policy backtest](docs/screenshots/03-policy-backtest.png)
![Staleness benchmark](docs/screenshots/04-staleness.png)
![Equity-floor integrity benchmark](docs/screenshots/05-equity-floor.png)
![Artifact-integrity benchmark](docs/screenshots/06-artifact-integrity.png)
![Well-input contract benchmark](docs/screenshots/07-well-input-contract.png)

**0.5.0 — well-input contract.** The whole well payload is now
validated before any well is scored and structural corruption is
refused by field name (`WellContractError`, CLI exit 2, no sheet).
Measured on 38 one-field corruptions of the real example payload:
0.4.0 printed 25 harmful sheets and crashed 5 times — a negative last
depth scored STABLE (p_upper 0.661 → 0.043), `has_alternative:
"false"` applied the alternative-source discount, `crew_days: true`
became one crew-day, a missing district defaulted to `"-"`, and a
missing `wells` list printed an empty sheet. 0.5.0 refuses 38/38 by
name, the clean payload is identical, and genuine insufficient/stale
histories still return `MEASURE_FIRST`
(`scripts/well_input_benchmark.py`, `docs/well-input.json`; bars
pre-registered). Declared residuals: readings after `as_of` are
truncated (backtest semantics), unknown extra keys are ignored,
duplicate-date readings are kept, and depth outside [0, 2000] m is
refused (artesian above-surface readings are outside the model's
training domain). Headline metrics unchanged, declared not re-run.

**0.4.0 — artifact contract.** The shipped model is now validated whole
on load and refused by field name if malformed. Before, nothing was
validated: a missing `safety_kappa` silently defaulted to 1.0 (removing
the safety inflation), a missing regional slope silently defaulted, and
the features list was never compared with the code. Measured on 26
one-field mutations scored on the real Safford declining well
(ACT_NOW, p_upper 0.661): 0.3.0 silently scored 21/26 and crashed
unnamed on 5, with 8 harmful (e.g. swapped stump left/right → p_upper
0.035 STABLE; kappa 0.5 → PREPARE). 0.4.0 refuses 26/26 by name —
schema 22, embedded sha256 checksum the 4 schema-valid-but-wrong —
and the sheet now carries the model fingerprint and decision date
(`scripts/artifact_integrity_benchmark.py`,
`docs/artifact-integrity.json`; bars pre-registered). Model values and
headline metrics unchanged.

**0.3.0 — equity-floor integrity.** The equity pool now admits only the
ACT_NOW wells themselves of districts whose ACT_NOW work has not
started. Before, any job from such a district was eligible, so a large
PREPARE well could consume the district's equity slot while its
ACT_NOW well waited: measured on 1,739 seeded district scenarios,
that bypass happened in 67.0% of districts and pushed the mean first
ACT_NOW start to day 24.1; after the fix, 0.0% and day 10.6
(`docs/equity-floor.json`). On the real-data backtest (equal people
per well, so PREPARE rarely outscores ACT_NOW) the fix moves protected
share 0.2762 → 0.2765, worst district unchanged — the bypass bites
exactly when people counts differ, as they do in deployment.
Impossible allocation inputs are now refused by name instead of
clamped, and duplicate well names across districts no longer collapse.

## Quick start

```bash
pip install .
birgate assess examples/southwest-wells.json          # human sheet
birgate assess examples/southwest-wells.json --json   # machine output
```

Input is one JSON file: wells with `readings` ([date, depth_m] pairs),
`critical_depth_m`, `people`, `district`, `crew_days`, `travel_days`,
`has_alternative`, plus `crews` and `horizon_days`. See
`docs/cli-reference.md` and `examples/` (real USGS wells; people and
district inputs there are labelled illustrative). Wells with <6
readings or <1 year of history return `MEASURE_FIRST` — the gate
refuses to guess. So do wells whose last reading is more than 180 days
before the decision date (`as_of` in the payload, `--as-of`, else
today): the probability is "crossing within 180 days *of the last
reading*", and once that window has elapsed unseen there is nothing
honest to gate on. Measured on ~960 real wells, the pre-0.2.0 behaviour
(calling an old reading "today") cleared 6.8–7.3% of wells that then
crossed critical (`docs/staleness.json`).

No internet, no account, no dependencies: Python ≥3.9 standard library
only. The model is an auditable JSON file
(`src/birgate/data/model.json`); every number in a report traces to it.
A GitHub Action (`action.yml`) runs the gate in CI.

## Algorithm provenance

| Component | Source | What changed |
|---|---|---|
| GB stumps, logistic, Platt | Ready-made methods, implemented from scratch | Histogram stumps, numpy-only training, stdlib inference |
| Recession fit | Maillet (1905) linear reservoir + harmonic seasonality | **Adapted**: Huber IRLS, EB trend shrinkage, asymmetric acceleration blend; before/after measured |
| Safety κ | Odds-space inflation (author's earlier gates) | Calibrated to a declared 2% cleared-well tolerance |
| **NAWBA allocation** | **Original, from scratch** | Imminence window + superlinear travel cost + equity floor + alt-source discount for sparse-reading wells |

No claim of world-first anything: the gap is documented against the
searched sources in `docs/prior-art-and-market.md`, with its limits.

## Honest limits

- Training wells are US Southwest aquifers; transfer to Yemeni
  highland fractured/fossil aquifers is a **pilot hypothesis**, not a
  validated claim. Local calibration with even 20–30 wells of tape
  history is the intended first deployment step.
- Critical depth in training is a statistical proxy (own-history
  92nd percentile), not a measured pump intake.
- The backtest uses equal people per well and depth-based crew-days;
  the people term is unit-tested, not backtest-validated.
- A well already dry needs trucking now, whatever the model says.
  Decision support only — never a substitute for a water engineer.

## Docs

`docs/algorithms.md` (formulation, complexity, defence explanation) ·
`docs/benchmarks.md` · `docs/prior-art-and-market.md` ·
`docs/operations-and-safety.md` · `docs/architecture.md` ·
`docs/cli-reference.md` · `docs/faq.md` · `docs/adr/` ·
`docs/scorecard-and-harsh-judge.md`

Built with AI assistance, disclosed plainly: the author designed the
problem, algorithms and gates; AI helped implement and measure. Every
number above is reproducible from `scripts/fetch_data.py` +
`scripts/train.py`. MIT licence.
