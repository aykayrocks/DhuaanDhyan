"""Download hourly ERA5-based reanalysis for a point from the Open-Meteo Historical API.

Open-Meteo's archive serves ERA5 (and ERA5-Land) data without an API key. It is a
convenience mirror of reanalysis; for the final research version, cross-check against
the official Copernicus CDS download. Boundary-layer height availability in the archive
endpoint is requested optionally: if the API rejects it, we retry without it.
"""
import pandas as pd
import requests

URL = "https://archive-api.open-meteo.com/v1/archive"
CORE = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m",
        "wind_direction_10m", "surface_pressure", "precipitation"]


def _request(lat, lon, start, end, variables, models=None):
    params = {"latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
              "hourly": ",".join(variables), "timezone": "GMT", "wind_speed_unit": "ms"}
    if models:  # e.g. "era5". Default (None) lets Open-Meteo choose ("best match" across datasets).
        params["models"] = models
    r = requests.get(URL, params=params, timeout=120)
    r.raise_for_status()
    data = r.json()
    data["_request"] = {"url": r.url, "params": params}
    return data


def fetch_hourly(lat: float, lon: float, start: str, end: str, try_pblh: bool = True,
                 models: str | None = None) -> pd.DataFrame:
    """start/end as YYYY-MM-DD. Returns hourly DataFrame with a UTC `time` column."""
    data = None
    if try_pblh:
        try:
            data = _request(lat, lon, start, end, CORE + ["boundary_layer_height"], models)
        except requests.HTTPError as err:
            print(f"boundary_layer_height not accepted ({err}); retrying without it.")
    if data is None:
        data = _request(lat, lon, start, end, CORE, models)
    df = pd.DataFrame(data["hourly"])
    # Keep request/response metadata (grid point, elevation, units, URL) for provenance.
    df.attrs["response_meta"] = {k: v for k, v in data.items() if k != "hourly"}
    if "boundary_layer_height" not in df.columns:
        print("WARNING: no boundary_layer_height. Download PBLH from ERA5 (CDS) instead.")
    return df
