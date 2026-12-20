"""Central configuration: paths, coordinates and thresholds."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
RESULTS = ROOT / "results"
# ERA5 PBLH from Copernicus CDS, used only to fill hours Open-Meteo leaves empty (fetch-pblh-cds).
CDS_PBLH_RAW = DATA_RAW / "cds_pblh"
CDS_PBLH_CSV = DATA_RAW / "pblh_era5_cds.csv"

# Reference point for Delhi (central Delhi). Meteorology is taken at this point.
DELHI_LAT, DELHI_LON = 28.6139, 77.2090

# FIRMS search box (west, south, east, north): Punjab, Haryana, Delhi, western UP.
# This is a deliberately simple regional box, not a validated source region.
FIRE_BBOX = (73.5, 27.0, 78.5, 32.5)

# PM2.5 thresholds in ug/m3. 60 = Indian NAAQS 24-h standard;
# 120 / 250 = lower bounds of CPCB AQI "Very poor" / "Severe" PM2.5 bands.
PM25_NAAQS_24H = 60
PM25_VERY_POOR = 120
PM25_SEVERE = 250

# Project-defined seasons (NOT official IMD definitions).
WINTER_MONTHS = (11, 12, 1, 2)


def season_of(month: int) -> str:
    if month in WINTER_MONTHS:
        return "winter"
    if month in (3, 4, 5):
        return "pre-monsoon"
    if month in (6, 7, 8, 9):
        return "monsoon"
    return "post-monsoon"  # October
