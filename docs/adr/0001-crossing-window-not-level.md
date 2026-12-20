# ADR 0001 — Predict crossing within 180 days, not the level itself

Level regression (MAE in metres) does not answer the coordinator's
question: "will this well fail before the crew can get there?"
A 180-day crossing probability maps directly to crew scheduling and
trucking pre-positioning, and its calibration can be audited in
probability bins. The recession level forecast is kept as a feature
and a days-to-critical estimate, not as the headline output.
