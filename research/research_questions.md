# Research questions and what each can establish

| # | Question | Method in repo | Can establish | Cannot establish |
|---|----------|----------------|---------------|------------------|
| 1 | Winter vs non-winter PM2.5 | `seasonal_summary` | Descriptive difference | Why |
| 2 | PBL height / wind / temperature vs PM2.5 | Spearman, tertile bins, ventilation coefficient (PBLH × wind) | Association strength, season-stratified | Causation; effect size of each factor |
| 3 | Backward trajectories | **Not implemented** (HYSPLIT, Milestone 5, post-hackathon) | — | — |
| 4 | Fires + meteorology + monitors | `daily_fire_features`, models | Whether fire indicators add out-of-sample skill beyond meteorology | Fire contribution in µg/m³ |
| 5 | Local vs regional | **Not implemented** (needs trajectories or a CTM) | — | — |
| 6 | Same emissions, different PM2.5 under different meteorology | `conditional_bins` (fires_upwind tertiles within ventilation) | Descriptive stratified contrast | Mechanism |
| 7 | Winter Pollution Amplification Index | **Not implemented.** Proposed: standardized PM2.5 anomaly vs ventilation-coefficient anomaly. Needs justification and validation before use. | — | — |

## Terminology used in this project
Prediction (out-of-sample skill) ≠ correlation ≠ potential attribution (indicators) ≠ causal inference ≠
quantitative apportionment (needs speciation + receptor/CTM modelling). Only the first three are attempted.

## Known pitfalls
- Seasonality confounds almost everything: always stratify by winter/non-winter.
- Fire counts peak Oct–Nov, PM2.5 peaks Nov–Jan: lagged and seasonal confounding.
- Satellite AOD is column-integrated; not used here, and never to be equated with surface PM2.5.
