# DhuaanDhyan (धुआँ ध्यान) 

*"Dhuaan" means smoke, and "dhyan" means attention.*

DhuaanDhyan is a research prototype built for **WeMakeDevs × AWS Winter Hacks 2026**. It goes beyond measuring Delhi's pollution. It dwells into understanding the conditions that allow it to accumulate.

DhuaanDhyan is an environmental intelligence and research prototype that investigates severe winter PM2.5 episodes in Delhi by examining the interaction between pollution levels, meteorological conditions, atmospheric dispersion and potential regional emission indicators.

Most air-quality applications answer a straightforward question: How polluted is the air right now?

DhuaanDhyan explores a different question:

Why does pollution become so severe during certain periods, especially during winters and what environmental conditions contribute to its accumulation?

A high PM2.5 reading alone cannot explain a pollution episode. The concentration of particulate matter near the surface is influenced not only by emissions, but also by how pollutants are transported, dispersed and accumulated within the atmosphere.

During Delhi's winter, low wind speeds, shallow planetary boundary layers and stagnant atmospheric conditions can restrict pollutant dispersion. Regional biomass-burning activity may introduce additional emissions, while atmospheric chemistry can contribute to secondary particulate formation.

DhuaanDhyan brings these dimensions into a common analytical workflow to investigate how they coincide during severe pollution episodes.

- **Live dashboard:** https://dhuaandhyan.streamlit.app (hosted on Streamlit Community Cloud, reading its data from the AWS API below)
- **Live API (AWS):** https://b3zp078qob.execute-api.ap-southeast-2.amazonaws.com/summary
  (other routes: `/health`, `/seasonal`, `/correlations`, `/conditional`, `/episodes`, `/model`, `/timeseries`)
- **Dashboard:** Streamlit app in `dashboard/app.py`. It can read from local files or from the AWS API. See [4.4 Dashboard](#44-dashboard-dashboardapppy).

![DhuaanDhyan dashboard, Overview page](docs/images/dashboard_overview.jpg)

---

## 1. The problem

Every winter (November to February), Delhi's fine-particle pollution (PM2.5) rises to several times India's
safe limit. Public debate tends to blame **one** cause at a time: crop-stubble fires in Punjab and Haryana,
traffic, firecrackers, or "the weather". In reality, three things interact:

| Factor | What it means | Data used here |
|---|---|---|
| **A. Emissions** | What is put into the air | Ground monitors (CPCB). Satellite fire detections (NASA FIRMS). |
| **B. Transport** | Where the wind carries it | Wind speed and direction from ERA5 reanalysis |
| **C. Accumulation** | Whether it gets trapped near the ground | Boundary-layer height (PBLH), ventilation coefficient (PBLH × wind), temperature, humidity, rain |

DhuaanDhyan joins these into one clean daily dataset for Delhi (2022–2024). It then asks: *how different
is winter, and do days with stagnant, shallow air really line up with the worst pollution?*

## 2. Key findings (Delhi, 2 Jan 2022 – 31 Dec 2024, 1,095 days, 39 CPCB stations)

| Finding | Number |
|---|---|
| Mean PM2.5 over three years | **101 µg/m³** (India's 24-hour standard is 60) |
| Worst single day | **592 µg/m³** |
| Winter mean (Nov–Feb) vs monsoon mean (Jun–Sep) | **174** vs **42** µg/m³ |
| Winter days above the 60 µg/m³ standard | **98 %** |
| Severe episodes (3 or more days in a row above 120 µg/m³, CPCB "very poor") | **22 episodes, 286 days** |
| Winter median PM2.5 on the calmest third vs the windiest third of days | **210** vs **118** µg/m³ |
| Winter median PM2.5 on the least-ventilated third vs the best-ventilated third | **203** vs **118** µg/m³ |
| Winter Spearman correlation with PM2.5: wind speed / ventilation / PBLH | ρ = **−0.56 / −0.51 / −0.34** |
| Non-winter Spearman correlation: rain / humidity | ρ = **−0.68 / −0.65** |
| Same-day weather model, tested on Apr–Dec 2024 (Random Forest, R²) | **0.67** with PBLH/ventilation, 0.64 without (Ridge: 0.54 / 0.52) |
| "Tomorrow = today" persistence baseline (R²) | **0.81** |
| Winter median PM2.5 on days with the most vs fewest satellite fires upwind (3-day window) | **194** vs **158** µg/m³ |
| November vs May: average fire count (previous 3 days, within 600 km) and mean PM2.5 | **2,606 fires, 224 µg/m³** vs **1,929 fires, 79 µg/m³** |
| Random Forest R² when fire counts are added to weather | **0.70** (from 0.64) |

**In plain words:** in winter, the worst days come with still air and a shallow mixing layer, so pollution
has nowhere to go. Outside winter, rain is what clears the air, and better ventilation does *not* lower
PM2.5. That hints that dust and transported pollution matter more in those months. These are
**associations**, not proof of causes (see section 7).

**Models:** weather alone, on the same day, explains about two-thirds of day-to-day PM2.5 variation on unseen
later dates (R² 0.67). Adding boundary-layer height and ventilation improves this slightly (from 0.64). The
strongest predictor by far is the time of year (the seasonal cycle), followed by temperature, rain and wind.
A simple "today = yesterday" rule still does better (R² 0.81), because pollution builds up over several days.
The models are there to measure how much weather is *associated* with PM2.5. They are not a forecasting tool.

**Fires (NASA FIRMS, 269,741 VIIRS detections in Punjab, Haryana, Delhi, western UP and the foothills, 2022–2024):**
in winter, the third of days with the most fires upwind of Delhi have a median PM2.5 of 194 µg/m³, against 158
on days with the fewest. Fire counts improve the model a little (R² 0.64 → 0.70). The clearest lesson is about
**interaction**. May sees about three-quarters as many fires across the region as November, yet only about a third of the
PM2.5 (79 vs 224 µg/m³). In May the air mixes about 2.5 times higher (mean boundary layer 907 m vs 367 m) and
disperses what is emitted. Fewer of May's fires sit upwind of Delhi (about half as many as in November), so wind
direction plays a part too. Emissions matter most
when the weather traps them. Fire counts are a *potential source indicator*, not a measured contribution.

## 3. Datasets (all open; please credit them)

| Dataset | What we use | Where it comes from | Licence / citation |
|---|---|---|---|
| **India Air Quality Database** (XKDR Forum) | Hourly PM2.5 from **CPCB CAAQM** government monitoring stations, `city=Delhi`, 2022–2024 (≈ 950,000 hourly rows, 39 stations). US Embassy monitors are deliberately excluded. | API: https://airquality.xkdr.org (free personal key: https://airquality.xkdr.org/signup) | CC BY 4.0. Patnaik, A. (2026), *India Air Quality Database*, XKDR Forum, [doi:10.5281/zenodo.24869180](https://doi.org/10.5281/zenodo.24869180). Underlying data: Central Pollution Control Board (CPCB). |
| **ERA5 reanalysis via Open-Meteo** | Hourly temperature, humidity, wind, pressure, rain and boundary-layer height at one point in central Delhi (28.6139 N, 77.2090 E) | Open-Meteo Historical Weather API: https://open-meteo.com/en/docs/historical-weather-api | CC BY 4.0 (Open-Meteo). ERA5 by Copernicus Climate Change Service / ECMWF. |
| **ERA5 hourly data on single levels** (Copernicus CDS) | Boundary-layer height **only** for Jan–Jun 2024, where Open-Meteo's archive has a hole (4,368 hours) | Copernicus Climate Data Store: https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels. Part was read from Google's public ARCO-ERA5 copy of the same field: https://github.com/google-research/arco-era5 | Copernicus licence. Hersbach et al. (2023), [doi:10.24381/cds.adbb2d47](https://doi.org/10.24381/cds.adbb2d47) |
| **NASA FIRMS** | VIIRS active-fire detections over Punjab, Haryana, Delhi and western UP | https://firms.modaps.eosdis.nasa.gov (free MAP_KEY) | NASA open data |

**How the PBLH gap was found and filled:** Open-Meteo returns no boundary-layer height for 1 Jan – 30 Jun 2024
for *any* ERA5 model option, and the same hole appears in London, New York and Sydney. So it is a gap in
their archive, not a download bug. Those hours are filled from the official ERA5 for the same UTC hour, and
nothing is ever interpolated. Every hour is tagged with its source. On 744 overlapping hours, the two sources
agree within 1.3 m (r = 0.99999). Details: `research/dataset_audit.md` and `summary.json → pblh_fill`.

Raw and processed data are **not** committed, because of size and licence terms. The commands in section 6
download them again.

**Images.** Dashboard header photo: [*Delhi air pollution 2019*](https://commons.wikimedia.org/wiki/File:Delhi_air_pollution_2019.jpg)
by Prami.ap90, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), via Wikimedia Commons (resized).
Logo: drawn by the project author over a photo of India Gate from Invest India's
[*Project Breathe* blog post](https://www.investindia.gov.in/team-india-blogs/project-breathe-resolving-delhis-pollution-through-technology-and-innovation).

## 4. How it works

```
 XKDR / CPCB hourly PM2.5 ─┐
 ERA5 meteorology ─────────┼─► clean ─► daily ─► analysis ─► results/*.json ─┬─► Streamlit dashboard (local)
 NASA FIRMS fires ─────────┘  (provenance,              (seasonal, episodes,  │
                               exclusions logged)       correlations, models)  └─► S3 ─► Lambda ─► API Gateway
                                                                                       (deployed with AWS SAM)
```

### 4.1 Ingestion (`src/ingestion/`)
- `xkdr.py`: downloads PM2.5 month by month, because the API times out at 90 seconds. It saves each month
  untouched with a `manifest.json` of URLs, SHA-256 hashes and row counts (the key itself is never saved). It
  rejects truncated or malformed responses.
- `meteo_openmeteo.py`: downloads the hourly ERA5 weather variables from Open-Meteo.
- `pblh_cds.py` and `diagnose_pblh.py`: find the PBLH gap, then fetch or import ERA5 PBLH from Copernicus CDS
  and check that it agrees with Open-Meteo where both have data.
- `firms.py`: optional fire detections.

### 4.2 Cleaning (`src/preprocessing/`) and provenance (`src/provenance.py`)
- A **station-day** needs at least 16 valid hours. A **city-day** is the mean of at least 5 valid stations.
  A sensitivity table for 1, 3, 5, 8 and 10 stations is reported, so the choice is visible.
- Negative or impossible values are removed and counted. Constant runs of 24 hours or more are flagged.
- **Missing PM2.5 is never filled in.** Missing days stay missing.
- Weather is converted from UTC to IST before daily averaging, to match CPCB's IST timestamps.
- By default, analysis refuses to run unless the PM2.5 data carries verified CPCB/XKDR provenance.

### 4.3 Analysis (`src/analysis/`, `src/attribution/`, `src/models/`)
- Seasonal summary (winter = Nov–Feb, a project definition rather than an IMD one) and severe-episode detection.
- Spearman correlations and tertile (thirds) contrasts, computed **separately for winter and non-winter**,
  because season confounds almost everything.
- Fire indicators upwind of Delhi (when FIRMS data is present). These are a potential-source indicator only.
- Baseline models (persistence and mean) on a **chronological** train/test split (train up to Apr 2024, test
  after). Ridge regression and Random Forest (scikit-learn, `requirements-ml.txt`), with permutation importance. (On Windows machines with an Application Control policy, scikit-learn's compiled files can be blocked. The published results were produced by the same `analyze` command, on the same input files, in a Linux environment.)

### 4.4 Dashboard (`dashboard/app.py`)
An interactive Streamlit and Plotly app. It shows **only** pipeline outputs (`results/*.json`, or the same files served
by the AWS API), and labels each chart as descriptive, correlation or prediction. PM2.5 colours follow the CPCB
National AQI categories for 24-hour PM2.5 (Good 0–30 up to Severe 250+), so a colour always means the same thing.

| Page | What it shows |
|---|---|
| **Overview** | Headline numbers (days analysed, mean and highest daily PM2.5, study period), three key findings computed from the results, and the daily city-mean PM2.5 series with CPCB category bands shaded behind it. |
| **Seasonal** | Mean PM2.5 for winter, pre-monsoon, monsoon and post-monsoon, coloured by CPCB category, with medians, 90th percentiles and the share of days above the NAAQS. |
| **Meteorology & fires** | Spearman correlations between PM2.5 and each weather variable for all days, winter only, or non-winter, plus median PM2.5 in low, middle and high tertiles of each condition. |
| **Episodes** | Every run of 3+ days above the CPCB "very poor" line, with its peak and the mean weather during it. |
| **Models** | Chronological train/test results for the baselines, Ridge and Random Forest, with permutation importance. |
| **About & limits** | Limitations, what is not claimed, and data and image credits. |

**Data source switch.** In the sidebar, **"Read from AWS API"** makes the same app read from the live API instead of
local files. Leave it off to read `results/` on your machine. Setting `DHUAANDHYAN_API_URL` turns it on by default.

**Run it** (from the repository root, so the theme in `.streamlit/config.toml` is picked up):
```powershell
python -m streamlit run dashboard\app.py
```

![Dashboard key findings and daily PM2.5 series](docs/images/dashboard_findings.jpg)

### 4.5 AWS architecture (`aws/`)
Defined with **AWS SAM** (`aws/template.yaml`) and deployed as one CloudFormation stack in `ap-southeast-2`:

| AWS service | Role |
|---|---|
| **Amazon S3** | Stores the result JSON files. The bucket is private, encrypted with SSE-S3, and blocks all public access. |
| **AWS Lambda** (Python 3.12) | `aws/functions/api/app.py` reads the requested result from S3 using a read-only IAM role (no keys in code) and returns it as JSON. |
| **Amazon API Gateway** (HTTP API) | Public `GET` routes, throttled to 5 requests/s (burst 10) as a cost guard-rail |
| **AWS SAM CLI / CloudFormation** | One-command, repeatable deployment and teardown |

The dashboard's **"Read from AWS API"** switch makes the same app read from the cloud instead of local files.

## 5. Repository layout
```
aws/            SAM template, Lambda function, sample event
dashboard/      Streamlit app (app.py) and its images (assets/)
docs/           RUNBOOK.md (step-by-step commands), research notes
research/       Dataset audit, research questions, literature to-do
scripts/        upload_results.py (results → S3)
src/            ingestion, preprocessing, analysis, attribution, models, pipeline, CLI
tests/          pytest suite (44 tests: ingestion, cleaning, provenance, pipeline, Lambda handler)
```

## 6. Run it yourself (Windows PowerShell; full detail in `docs/RUNBOOK.md`)
```powershell
py -3.12 -m venv .venv; .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q

$env:XKDR_API_KEY = "your_key"                      # free: https://airquality.xkdr.org/signup
python -m src.cli fetch-xkdr   --start 2022-01-01 --end 2024-12-31
python -m src.cli process-xkdr --start 2022-01-01 --end 2024-12-31 --min-stations 5
python -m src.cli fetch-meteo  --start 2022-01-01 --end 2024-12-31
python -m src.cli fetch-pblh-cds --start 2023-12-01 --end 2024-07-31   # needs a free CDS account, see RUNBOOK
python -m src.cli analyze
python -m streamlit run dashboard\app.py
```
**Deploy the API to AWS** (needs AWS CLI and SAM CLI):
```powershell
aws login --region ap-southeast-2
cd aws; sam validate; sam deploy --guided; cd ..
python scripts\upload_results.py <ResultsBucketName from the deploy output>
$env:DHUAANDHYAN_API_URL = "<ApiUrl from the deploy output>"
python -m streamlit run dashboard\app.py
```
To tear it down: empty the bucket, then run `sam delete`.

## 7. What the results are, and are not

| Output | What it is |
|---|---|
| Seasonal means, episodes | Descriptive |
| Spearman correlations, tertile contrasts | **Correlation**, confounded by season and shared weather |
| Models with a chronological holdout | **Prediction / explained variance**, not causation |
| Fires upwind of Delhi | **Potential source indicator** only (single-point mean wind, not a trajectory) |
| Quantitative source apportionment | **Not done.** It needs chemical speciation or a validated transport model. |

Other limitations: PM2.5 is a city-wide mean of the monitors available, and coverage varies. Weather comes
from one ~25 km reanalysis grid point, not from the monitors. CPCB labels its readings preliminary. No
secondary-aerosol chemistry is included. **Nothing here shows that wind direction or a fire count proves a
source.**

## 8. What's next (after the hackathon)
- HYSPLIT back-trajectories, to replace single-point wind with real air-mass paths
- Fire analysis with real back-trajectories, and the hill/forest fires in the search box separated from crop fires
- More cities across the Indo-Gangetic Plain, and station-level (not only city-mean) analysis
- A proper literature review, before making any scientific claim (`research/literature_review.md`)
- Hosting the dashboard publicly
