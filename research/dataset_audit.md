# Dataset audit

Status legend: **DOCUMENTED** = stated by the data provider (checked 2026-12-17); **PENDING** = needs the real
download; **VERIFIED** = measured from files on this machine. Nothing below marked VERIFIED has been filled in
yet except what you have measured yourself. After running the pipeline, the exact numbers are written to
`research/dataset_audit_generated.md` and `data/processed/aq_provenance.json`.

## 1. Air quality — XKDR India Air Quality Database (CPCB CAAQM)
| Item | Status | Detail |
|---|---|---|
| Access | DOCUMENTED | REST API `https://airquality.xkdr.org/v1/…` with a bearer key; free key via https://airquality.xkdr.org/signup (name + email, Cloudflare human check, key shown once). Bulk monthly Parquet also available. |
| Demo key | DOCUMENTED | Public demo key is capped at 10,000 rows/query and reads only 2024 bulk files → **not usable for 2022–2023; not used by this project**. |
| Limits | DOCUMENTED | Personal key: no row cap or rate limit; queries time out at 90 s (so we download month by month). |
| Coverage | DOCUMENTED | Hourly, Jan 2009 – Nov 2026 (last published 24 Nov 2026), 647 stations, two sources: `cpcb_caaqm`, `us_embassy`. |
| Time stamps | DOCUMENTED | CPCB: naive IST, on the hour. US Embassy: UTC at :30 (**never mixed here**: we request `source=cpcb_caaqm` and the loader rejects `DS…` ids or non-CPCB sources). |
| Values | DOCUMENTED | "As received": no gap filling, outlier removal or calibration. Units harmonised in spelling (µg/m³). CPCB itself labels readings preliminary / not fully validated. |
| Licence | DOCUMENTED | CC BY 4.0; credit "India Air Quality Database, XKDR Forum" + CPCB CAAQM. Citation: Patnaik, A. (2026), doi:10.5281/zenodo.24869180. |
| Raw CSV column names | PENDING | The docs show `collected_at`, `station_id`, `parameter_name`, `value` for Parquet; the CSV export is assumed to match. The loader fails loudly and prints the actual columns if not. |
| Delhi station count / missingness / date coverage | PENDING | See generated audit after `process-xkdr`. |
| "Delhi" definition | NOTE | API filters `city=Delhi` (exact match). Noida, Gurugram, Faridabad etc. are separate cities and excluded. |

### Processing rules (implemented in `src/preprocessing/`)
- Station-day: mean of hourly values, needs ≥16 valid hours, else NaN.
- City-day: unweighted mean over valid stations, needs ≥ `min_stations` (default 5, a judgement call, not a
  standard) else NaN. Valid-day counts for thresholds 1/3/5/8/10 are reported so the choice is transparent.
- Missing days stay NaN; only integer counts are zero-filled. Negative / implausible values are nulled and counted.
- Constant runs ≥24 h are *flagged and reported*, not removed.

## 2. Meteorology — ERA5-based, via Open-Meteo archive
| Item | Status | Detail |
|---|---|---|
| File | VERIFIED (by you) | `data/raw/meteo_hourly.csv`: 26,304 hourly rows, Jan 2022–Dec 2024, UTC, point (28.6139 N, 77.2090 E). |
| PBLH gap | VERIFIED (by you) | `boundary_layer_height` missing for 4,368 rows (= exactly 182 days), all in 2024. |
| Cause of gap | VERIFIED (2026-12-19) | One block, 2024-01-01 00:00 → 2024-06-30 23:00 UTC; all other columns complete. Re-requesting Open-Meteo for the gap returns 0 non-null PBLH with the default selection, `models=era5` and `models=era5_seamless`; edges match the file exactly (values to 2023-12-31 23:00, again from 2024-07-01 00:00). Same gap at London, New York and Sydney. ERA5-Land has no PBLH; IFS has PBLH only from 2024-09-01. So it is a hole in Open-Meteo's ERA5 PBLH archive, not a downloader or dataset-selection issue. |
| Gap fill | RULE | PBLH for the gap comes from Copernicus CDS `reanalysis-era5-single-levels` (`boundary_layer_height`), nearest 0.25° grid point, via `fetch-pblh-cds`. Only hours null in Open-Meteo are filled, matched on the exact UTC hour; each hour carries `pblh_source`. Overlap hours (fetch a month either side) are compared and reported in `summary.json → pblh_fill.overlap_check`; do not use the fill if they disagree. Licence: Copernicus; cite Hersbach et al. (2023), DOI 10.24381/cds.adbb2d47. **Used (2026-12-20):** Dec 2023 from a CDS web download; 2024-01-01 → 2024-07-01 from Google's public ARCO-ERA5 copy of the same ERA5 field (`gs://gcp-public-data-arco-era5/raw/date-variable-single_level/…/boundary_layer_height/surface.nc`, grid point 28.5 N 77.25 E), checked against the CDS file on 2023-12-31 (max diff 0.035 m). Result: all 4,368 gap hours filled, 0 still missing; overlap with Open-Meteo on 768 hours: mean abs diff 1.3 m, r = 0.99999. |
| Handling | RULE | Never imputed. Daily PBLH/ventilation require ≥20 valid hourly values. Every PBLH-dependent result reports how many days it excludes. |
| Time alignment | RULE | UTC → IST (+5:30) before daily aggregation, matching IST-stamped CPCB days. |
| Spatial | NOTE | One grid point (~25 km); monitors are spread across the city. |

## 3. Fires — NASA FIRMS (optional, not yet downloaded)
Requires a free MAP_KEY. Low-confidence VIIRS detections are filtered. Fire indicators are **potential source
indicators only**.

## 4. Trajectories — HYSPLIT: not implemented.
