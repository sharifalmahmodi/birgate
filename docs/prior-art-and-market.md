# Prior art, suffering scale, and market

## Suffering, with named sources
- Yemen: 14.5M+ people lack clean water/sanitation (UNDP, via
  Wikipedia summary); Oxfam (2026) puts 17M without sufficient clean
  water/WASH. Sanaa basin: water table falling 6–8 m/yr, ~13,000
  wells, extraction ~2× recharge; 45,000–70,000 unregulated wells
  nationally; agriculture >90% of withdrawals (FAO/ReliefWeb, Oxfam).
- Global: groundwater is ~half of drinking-water supply and ~43% of
  irrigation (UNESCO WWDR, widely cited); 2.2B people lack safely
  managed drinking water (WHO/UNICEF JMP). Well failure forces
  trucking at 5–20× piped cost in humanitarian WASH operations
  (sector rule of thumb, labelled as such).

## Prior art searched (2026-12-20)
| Approach | What it does | Gap vs BirGate |
|---|---|---|
| USGS logistic threshold forecasts (Dudley et al.) | P(level below threshold) per well, 102 wells | No allocation, no gate, no sparse-tape handling |
| France AutoML groundwater (arXiv:2506.22461) | Level-category classification, 1,500+ wells, telemetry-rich | Classification, not crossing window + crew allocation; needs national monitoring data |
| MODFLOW / FEFLOW | Numerical aquifer simulation | Needs hydraulic parameters tape programmes lack |
| NASA LHASA (landslide analogue) | ML hazard nowcast | Different hazard; shows incumbents ship nowcasts without allocation |
| iRAP/TARVA (road analogue) | EB risk + intervention selection | Different domain; allocation there assumes engineered CMFs |

Gap claimed, bounded to searched sources: sparse irregular tape
readings + 180-day crossing probability + days-to-critical imminence
+ equity-floored crew allocation + Arabic field sheet, offline and
zero-dependency. Not claimed: first groundwater ML, first allocation
algorithm, or validated Yemeni performance.

## Who pays, and why
- **Payer**: WASH clusters / NGOs (UNICEF, Oxfam, ICRC water teams),
  municipal water authorities, and well-drilling/rehabilitation
  contractors who must sequence jobs. Pain: a crew sent to the wrong
  well first means a village trucks water for months.
- **Alternatives & prices**: telemetry loggers ($500–2,000/well
  installed, labelled estimate) are unaffordable at 10k-well scale;
  MODFLOW studies are consultant-priced per basin; status quo is
  loudest-village-first. BirGate's wedge is tape data that already
  exists in notebooks.
- **Revenue model (primary)**: paid local-calibration packs — fit κ,
  regional slope and gate thresholds to a basin's own well history,
  deliver the Arabic sheet workflow and training. **Fallback**:
  hosted multi-district dashboard for authorities with connectivity.
  No revenue, customers or pilots are claimed today; outreach texts
  are prepared for the author's decision, never sent automatically.
- **Adoption friction**: one JSON file, any laptop, no account, Arabic
  output. The hard part is digitising notebooks — the MEASURE_FIRST
  gate turns that into a concrete first task instead of a blocker.
