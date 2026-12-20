"""Download NASA FIRMS active-fire detections (needs a free MAP_KEY).

Get a key at https://firms.modaps.eosdis.nasa.gov/api/map_key/ and set the environment
variable FIRMS_MAP_KEY. The area API returns at most 5 days per request, so we chunk.
Sources: VIIRS_SNPP_SP (standard processing, historical) or VIIRS_SNPP_NRT (recent).
"""
import io
import time

import pandas as pd
import requests

BASE = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"


def fetch_firms(map_key: str, bbox: tuple, start: str, end: str,
                source: str = "VIIRS_SNPP_SP") -> pd.DataFrame:
    west, south, east, north = bbox
    frames = []
    for chunk_start in pd.date_range(start, end, freq="5D"):
        days = min(5, (pd.Timestamp(end) - chunk_start).days + 1)
        url = f"{BASE}/{map_key}/{source}/{west},{south},{east},{north}/{days}/{chunk_start:%Y-%m-%d}"
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        if r.text.strip() and not r.text.lower().startswith("invalid"):
            frames.append(pd.read_csv(io.StringIO(r.text)))
        else:
            print(f"Unexpected FIRMS response for {chunk_start:%Y-%m-%d}: {r.text[:80]!r}")
        time.sleep(0.5)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
