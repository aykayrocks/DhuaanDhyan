# DhuaanDhyan (धुआँ ध्यान)

Research prototype: why does Delhi get severe winter PM2.5, and how do emissions, transport and
accumulation (boundary layer, stagnation) interact? Built for WeMakeDevs AWS Winter Hacks 2026.

```
XKDR/CPCB hourly PM2.5 ─┐                                   ┌─ Streamlit dashboard
ERA5 meteorology ───────┼─ clean → daily → analysis ─ results/*.json ─┤
(NASA FIRMS, optional) ─┘   (provenance + exclusions)         └─ S3 → Lambda → API Gateway (SAM, local-first)
```

## Real data used
- **PM2.5:** *India Air Quality Database*, XKDR Forum, CPCB CAAQM stations (CC BY 4.0; doi:10.5281/zenodo.24869180).
  US Embassy monitors are excluded. Needs a free personal API key — see `docs/RUNBOOK.md`.
- **Meteorology:** ERA5-based hourly reanalysis via Open-Meteo (CC BY 4.0), one point in Delhi.
  Open-Meteo has no boundary-layer height for Jan–Jun 2024; those hours are filled from the official ERA5
  on Copernicus CDS (`fetch-pblh-cds`, same reanalysis, same UTC hour, never interpolated). Each hour is
  tagged with its source and `summary.json → pblh_fill` reports the fill and an overlap check.

By default, analysis requires CPCB CAAQM provenance from the XKDR download
(`data/processed/aq_provenance.json`). Other CSV sources can be processed only with a
user-supplied `--source-name`; their provenance remains explicitly unverified and analysis
requires the deliberate `--allow-unverified` option. Neither path fills missing PM2.5 values.

## Commands (PowerShell, project root)
`python -m pip install -r requirements.txt` · `python -m pytest -q` · `python -m src.cli --help` ·
`python -m streamlit run dashboard\app.py`. Full sequence: `docs/RUNBOOK.md`.

## What the results are — and are not
| Output | Epistemic status |
|---|---|
| Seasonal means, episodes | Descriptive |
| Spearman correlations, tertile contrasts | **Correlation** (confounded by season and shared weather) |
| Models with chronological holdout | **Prediction / explained variance** — not causal |
| Fires upwind of Delhi | **Potential source indicator** only (single-point mean wind, not a trajectory) |
| Quantitative source apportionment | **Not done** — needs speciation or a validated model |
Nothing here shows that wind direction or a fire count *proves* a source.
Limitations are written into `results/summary.json` and shown in the dashboard.
