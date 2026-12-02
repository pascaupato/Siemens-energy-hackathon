"""
Organisers' weather API (HackSTEM, Siemens Energy / Omterra).

Confirmed by the Q&A (27 Nov 2026) and live tests (28 Nov 2026):
  POST URL  {"from": ms, "to": ms, "coordinates": [{"lat":..,"lon":..}], "variables": [...]}
  -> {"data":[{"coordinate","nearestCoordinate","variables":[{"name","series":[{"date","value"}]}]}]}
  No key, no rate limit, 10-minute steps, UTC. "variables": [] returns all 56 variables.
  Coverage seen: northern Germany, year 2025. Points outside return nearestCoordinate = null.
  Weather data must come only from this API (Q&A, section 2).
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request

import pandas as pd

URL = ("https://fnsbxsrvsdsdojwe01-g3d8a4ajdmg4dtaw.westeurope-01.azurewebsites.net"
       "/api/timeseries/simulation/json")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "cache", "api")

# API identifier -> challenge variable. Our reading of the identifiers; organisers confirm them on 3 Dec.
# Edit config/variables.json on the day instead of this file.
DEFAULT_MAP = {
    "wind_speed": {"api": ["ws_10m"], "agg": "first", "unit": "m/s"},
    "wind_gust": {"api": ["wg_10m"], "agg": "first", "unit": "m/s"},
    "temperature": {"api": ["t_2m"], "agg": "first", "unit": "°C"},
    "humidity": {"api": ["r_50m"], "agg": "first", "unit": "%"},
    "precipitation": {"api": ["tp"], "agg": "first", "unit": "mm"},
    "blade_ice": {"api": ["ia_bld1", "ia_bld2", "ia_bld3"], "agg": "max", "unit": "kg/m²"},
    "lightning": {"api": ["lpi"], "agg": "first", "unit": "%"},
    "visibility": {"api": ["vis"], "agg": "first", "unit": "m"},
    "dew_point": {"api": ["d_2m"], "agg": "first", "unit": "°C"},
}


def load_map(path: str | None = None) -> dict:
    path = path or os.path.join(ROOT, "config", "variables.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return {k: v for k, v in json.load(f).items() if not k.startswith("_")}   # "_note" keys are comments
    return DEFAULT_MAP


def utc(ts) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def ms(ts) -> int:
    return int(utc(ts).timestamp() * 1000)


def fetch(start, end, coords, variables=None, retries=3, use_cache=True) -> dict:
    """One call for every point. Cached on disk so the team can work without connection."""
    body = {"from": ms(start), "to": ms(end),
            "coordinates": [{"lat": a, "lon": b} for a, b in coords],
            "variables": list(variables or [])}
    key = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
    path = os.path.join(CACHE, f"{key}.json")
    if use_cache and os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=180) as r:
                data = json.loads(r.read().decode())
            os.makedirs(CACHE, exist_ok=True)
            with open(path, "w") as f:
                json.dump(data, f)
            return data
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"Weather API unavailable after {retries} attempts: {last}")


def raw_frames(resp: dict) -> list[pd.DataFrame]:
    out = []
    for item in resp.get("data", []):
        cols = {v["name"]: pd.Series({p["date"]: p["value"] for p in v["series"]}, dtype="float64")
                for v in item.get("variables", [])}
        df = pd.DataFrame(cols)
        if not df.empty:
            df.index = pd.to_datetime(df.index, utc=True)
            df = df.sort_index()
        df.attrs.update(coordinate=item.get("coordinate"), nearest=item.get("nearestCoordinate") or {})
        out.append(df)
    return out


def tidy(df: pd.DataFrame, vmap: dict | None = None) -> pd.DataFrame:
    """API names -> challenge names (wind_speed, wind_gust, ...)."""
    vmap = vmap or load_map()
    t = pd.DataFrame(index=df.index)
    for name, spec in vmap.items():
        cols = [c for c in spec["api"] if c in df]
        if not cols:
            continue
        t[name] = df[cols].max(axis=1) if spec.get("agg") == "max" else df[cols[0]]
        if spec.get("scale"):                       # e.g. tp per 10-min step → mm/h
            t[name] = t[name] * float(spec["scale"])
    t.attrs = dict(df.attrs)
    return t


def api_variables(vmap: dict | None = None) -> list[str]:
    vmap = vmap or load_map()
    return sorted({c for spec in vmap.values() for c in spec["api"]})


def site_frame(lat, lon, start, end, vmap=None) -> pd.DataFrame:
    vmap = vmap or load_map()
    resp = fetch(start, end, [(lat, lon)], api_variables(vmap))
    raw = raw_frames(resp)[0]
    if raw.empty or raw.attrs["nearest"].get("lat") is None:
        raise ValueError(f"No data for ({lat}, {lon}) between {start} and {end}: outside the API's area or dates")
    return tidy(raw, vmap)
