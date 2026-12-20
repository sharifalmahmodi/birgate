# Operations and safety

## Runbook
1. Digitise readings per well (date, depth m). Flag reference-point
   changes — a moved measuring point looks exactly like a jump.
2. Set `critical_depth_m` from the pump intake, not from memory.
3. Run `birgate assess wells.json`. ACT_NOW wells get crew dates;
   MEASURE_FIRST wells get a monthly tape schedule.
4. Re-run after each reading round; keep the JSON outputs — the
   predicted-vs-realised log is your local calibration evidence.
5. After ~30 judged wells have 180-day outcomes, recalibrate κ and
   gate thresholds locally before trusting STABLE clearances.

## Safety rules
- Already-dry well ⇒ trucking now; the model is irrelevant.
- Never lower a pump below the screened interval on model advice;
  a water engineer owns that decision.
- A STABLE gate is a statement about 180 days at a 2% cleared-well
  tolerance on US Southwest wells — not a guarantee anywhere.
- Do not publish well coordinates of vulnerable communities without
  the owner's consent; the tool itself stores nothing and phones home
  to no one.

## Rollback / failure
The tool is a pure function of its input file and model.json. To roll
back, restore the previous model.json (versioned in git) — outputs are
reproducible byte-for-byte. If readings stop arriving, gates freeze at
their last values; treat any gate older than one reading cycle as
MEASURE_FIRST operationally.
