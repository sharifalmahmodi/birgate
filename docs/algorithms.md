# Algorithms

## 1. Adapted known algorithm — recession fit for sparse tape readings

**Original.** Maillet (1905) linear-reservoir recession: discharge (and,
by analogy, water-table depth) relaxes exponentially toward equilibrium;
in log/linearised form with seasonality, depth(t) = a + b·t +
A·sin(2π·doy/365) + B·cos(2π·doy/365), fitted by least squares. This is
the standard first model in hydrogeology textbooks.

**Why plain OLS fails here.** Tape programmes produce (a) occasional
gross outliers (misread tape, wrong reference point), (b) short records
for new wells, where the OLS trend is mostly noise, and (c) accelerating
decline when a new borehole field starts pumping nearby — OLS averages
the acceleration away.

**Adaptation (all three measured together, `features.recession_fit`).**
1. Huber IRLS (k = 1.345·MAD scale, 4 iterations) — bounded influence
   per reading.
2. Empirical-Bayes shrinkage of slope b toward the regional median
   (0.02 m/yr on training wells) with weight 2/(2+span_years).
3. Asymmetric blend: if the last-year OLS slope exceeds the fitted
   slope, move halfway toward it (follow acceleration, ignore
   deceleration — the safe direction for a drying gate).
Forecasts are anchored to the latest actual reading (level correction).

**Before/after, same 31,477 held-out decision samples**
(`docs/evaluation.json`): 180-day depth MAE plain 1.302 m → adapted
**1.271 m** (persistence 1.473 m); crossing-score AUC plain 0.778 →
adapted **0.785** (margin-only 0.732). The win is modest and printed
as such; the recession forecast is one feature (`forecast_margin`) of
the shipped model — removing it costs AUC 0.888 → 0.885 on fold 0.

**Rejected variants.** A survival-form urgency and an exponential-slack
urgency for NAWBA (below) measured worse and were replaced; a
sector-dryness style modulation was not attempted here because no
wind/sector analogue exists for wells. Selection bias: adaptation
constants (Huber k, shrinkage 2/(2+span), 0.5 blend) were chosen from
standard practice, not tuned on the test folds; NAWBA constants were
selected on the policy backtest and are disclosed as such.

## 2. Original algorithm — NAWBA (نوبة)

**Problem.** Allocate C crews over a horizon H to wells i, each with
crossing probability p_i (180-day), estimated days-to-critical d_i,
people served n_i, job length crew_i, travel travel_i, alternative
source flag, and district. A job protects its people only if it
completes before the well crosses. Districts must not be abandoned.

**Why ready-made methods do not solve this combination.** Knapsack /
greedy-by-risk ignores the crossing window and equity. USGS logistic
threshold forecasts stop at p_i. AutoML level classifiers assume
telemetry and classify state, not crew windows. MODFLOW needs aquifer
parameters tape programmes do not have. In the sources searched
(`prior-art-and-market.md`), no method combines sparse irregular
readings + crossing window + equity floor + alternative-source
discount + travel-superlinear cost, offline.

**Formulation.** Day-by-day greedy: repeatedly assign the earliest-free
crew to the unscheduled ACT_NOW/PREPARE well maximising

    score_i = n_i · p_i · imminence(d_i) · alt_i / (crew_i + travel_i)^1.25
    imminence(d) = 0.5 + 0.5·exp(-d/90),  alt_i = 0.4 if alternative else 1

subject to the equity floor: while day < H/5, only the ACT_NOW wells
themselves of districts whose ACT_NOW work has not started are
eligible (0.3.0; 0.2.0 admitted any job from such a district, letting
a large PREPARE well consume the equity slot — bypass measured in
`docs/equity-floor.json`). Travel always consumes crew
time in the schedule (physics); ablations toggle only the score.

**Complexity.** O(J²) score evaluations for J jobs, O(J) memory —
trivially fast for thousands of wells, no solver dependency.

**Correctness/edge cases.** Wells below PREPARE are never scheduled
(monitor instead); MEASURE_FIRST wells are excluded upstream; a crew
never double-books (crew_free array); horizon is a hard stop; ties are
deterministic by input order. Failure mode: if p_i is miscalibrated
for a new aquifer, NAWBA faithfully optimises the wrong probabilities
— hence the κ safety inflation and the local-calibration requirement.

**Measured proof.** 48 quarterly snapshots, 2012–2023, 4,058 realised
crossings (`docs/benchmarks.md`): NAWBA beats probability-only,
margin-first, trend-first and random orders on protected share, and
the equity floor improves worst-district share at a small total cost.
Ablations: removing imminence, travel pricing or equity each changes
the result in the documented direction; the survival-urgency variant
(0.260) and exponential-slack variant were measured and rejected in
favour of the floored imminence term.

**Defence explanation (for the author to present).** "NAWBA is named
for the نوبة, the turn each farmer takes at a shared water source. It
exists because a probability is not a plan: two wells with the same
crossing probability are not equal if one dries in 60 days serving
2,000 people with no alternative and the other in a year serving 200
with a tanker route. NAWBA prices people, probability, imminence,
alternatives and travel into one score, guarantees every district's
worst well starts early, and was backtested against the orders a
coordinator would plausibly use instead — it protects more realised
crossings than any of them, and where a component did not help, we
printed that and removed it."

## 3. Safety κ

Gate decisions use odds-inflated probability p' = κp/(1-p+κp),
κ = 1.65, calibrated on grouped out-of-fold predictions so wells
cleared at p' < 0.10 realised crossings ≤2% (measured 1.97%). Odds
space keeps p' < 1 and bites hardest mid-range, where decisions flip.
