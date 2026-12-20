# DhuaanDhyan Runbook (Windows PowerShell, Python 3.12)

Run everything from the project root. Use `python -m …` (not bare `pip`/`pytest`/`streamlit`) because
Application Control may block launcher executables.

## 0. Setup (once)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
```

## 1. Fill the PBLH gap (Jan–Jun 2024) from Copernicus CDS
Open-Meteo's ERA5 archive has no boundary-layer height for 2024-01-01 → 2024-06-30 (any `models=`), so
those hours come from the official ERA5 on the Copernicus Climate Data Store.

One-time setup (free):
1. Register at https://cds.climate.copernicus.eu and log in.
2. Open the dataset "ERA5 hourly data on single levels from 1940 to present" → Download tab → accept the
   licence at the bottom (requests fail until you do).
3. Copy your personal access token from your CDS profile page into `%USERPROFILE%\.cdsapirc`
   (never into this folder):
```powershell
@"
url: https://cds.climate.copernicus.eu/api
key: PASTE_YOUR_TOKEN_HERE
"@ | Set-Content -Encoding ascii $env:USERPROFILE\.cdsapirc
python -m pip install -r requirements-cds.txt
```
Download (one request per month, each can queue a few minutes). Include December 2023 and July 2024 so
the two sources can be compared on hours both have:
```powershell
python -m src.cli fetch-pblh-cds --start 2023-12-01 --end 2024-07-31
python -m src.cli diagnose-pblh            # now also reports how many gap hours CDS fills
```
Check the printed `overlap_check`: mean absolute difference should be small (same reanalysis). If it is
large, stop and investigate before analysing. `analyze` uses `data\raw\pblh_era5_cds.csv` automatically when
it exists (`--no-cds-pblh` to compare without it); `summary.json → pblh_fill` records what was filled.
Raw NetCDFs stay in `data\raw\cds_pblh\` with `manifest.json` (request, hashes, no token).

If the command hangs but the CDS website shows the request as complete, download the `.nc` from your
CDS requests page and import it instead (any month range; the file is checked and copied, not moved):
```powershell
python -m src.cli import-pblh-cds $HOME\Downloads\FILE1.nc $HOME\Downloads\FILE2.nc
```
On the website use: ERA5 hourly data on single levels → Boundary layer height, the months you need, all
days, all 24 times, sub-region North 28.86 / West 76.96 / South 28.36 / East 77.46, format NetCDF.

To re-check the gap itself: `python -m src.cli diagnose-pblh --probe` (online; re-asks Open-Meteo).

## 2. Real PM2.5: get a key (≈1 minute, free)
1. Open https://airquality.xkdr.org/signup, enter name + email (organisation optional), pass the Cloudflare check.
2. **Copy the key immediately — it is shown once.** If lost, sign up again.
3. In PowerShell, for this window only (never write it into a file):
```powershell
$env:XKDR_API_KEY = "paste_your_key_here"
```
Do not use the public demo key: it is capped at 10,000 rows per query and reads only 2024 files.

## 3. Download, process, analyse
```powershell
python -m src.cli fetch-xkdr --start 2022-01-01 --end 2024-12-31
python -m src.cli process-xkdr --start 2022-01-01 --end 2024-12-31 --min-stations 5
python -m src.cli analyze
python -m streamlit run dashboard\app.py
```
- `fetch-xkdr` saves one untouched CSV per month in `data\raw\xkdr\` plus `manifest.json` (hashes, URLs, row
  counts; no key). Re-running skips existing months only when their manifest hashes match. It retries
  transient failures and refuses truncated, malformed, or incomplete monthly responses. A 10,000-row
  response is accepted when the API reports `X-Truncated: false` and a matching `X-Row-Count`; row count
  alone does not identify a demo key.
- `process-xkdr` writes `data\processed\city_daily_pm25.csv`, `aq_provenance.json` and
  `research\dataset_audit_generated.md`. **Read the audit and the `threshold_sensitivity` table before
  accepting `--min-stations 5`.**
- `analyze` requires valid CPCB CAAQM/XKDR provenance by default. `--allow-unverified` does not bypass
  missing, malformed, or non-XKDR provenance checks.

## 4. Alternative: explicitly identified non-XKDR CSV
For a user-supplied CSV from another source, provide a source label. This creates provenance marked
**unverified**; it does not claim that the file is CPCB/XKDR data. Review the data and provenance before
opting into analysis:
```powershell
python -m src.cli process-aq --input data\raw\YOUR_FILE.csv --source-name "City open-data export" --dayfirst
python -m src.cli analyze --allow-unverified
```
Use `--daily-input` for already-daily data and the `--timestamp-col`, `--station-col`, and `--pm25-col`
options when source column names are not detected. Missing PM2.5 observations remain missing.

## 5. Optional: fires
```powershell
$env:FIRMS_MAP_KEY = "your_key"
python -m src.cli fetch-firms --start 2022-10-01 --end 2023-02-28
```

## 6. AWS (not deployed by default — do the budget step first)
1. Billing → Budgets → monthly cost budget (e.g. $1) with email alerts.
2. `aws configure` with least-privilege credentials (never commit them).
3. `cd aws; sam validate; sam build` — then deploy only after you have reviewed costs.
4. `python scripts\upload_results.py YOUR_BUCKET` and set `$env:DHUAANDHYAN_API_URL`.
5. Tear down after the hackathon: empty the bucket, `sam delete`.

## 7. GitHub
`.gitignore` excludes `data/`, `results/`, `.venv`, secrets. Check `git status` shows no data or keys before pushing.

## Troubleshooting
- `XKDR_API_KEY is not set`: step 2.3 (the variable lives only in the current PowerShell window).
- `API rejected the key (HTTP 401/403)`: key mistyped, or sign up again.
- `Unrecognised XKDR schema`: the error prints the real column names — send them and the loader mapping gets a
  one-line fix in `COLS` (`src/preprocessing/xkdr.py`).
- Few valid days: compare `threshold_sensitivity` and the per-year valid days in the audit.
- `fetch-meteo` refuses to overwrite: raw files are immutable; use `--out-name`.
- `CDS is not set up`: step 1 setup (`.cdsapirc` missing or `cdsapi` not installed).
- CDS `403`/"required licences not accepted": accept the ERA5 licence on the dataset's Download tab.
