"""Readers for NASA POWER point files (CSV or JSON, as saved from the API or Data Access Viewer)."""
import json, re
import numpy as np, pandas as pd

def _read_csv(path):
    lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    meta, start = {}, 0
    if lines and lines[0].startswith("-BEGIN HEADER-"):
        end = next(i for i, l in enumerate(lines) if l.startswith("-END HEADER-"))
        for l in lines[1:end]:
            m = re.search(r"Elevation from MERRA-2: Average for .*?=\s*([-\d.]+)", l) or re.search(r"[Ee]levation.*?=\s*([-\d.]+)", l)
            if m and "elevation" not in meta:
                meta["elevation"] = float(m.group(1))
            if "Wh/m^2" in l or "MJ/m^2" in l or "kW-hr" in l or "MJ/hr" in l:
                meta.setdefault("unit_lines", []).append(l)
            u = re.match(r"\s*([A-Z0-9_]+)\s+.*\(([^()]*)\)\s*$", l)
            if u:
                meta.setdefault("units", {})[u.group(1)] = u.group(2)
        start = end + 1
    from io import StringIO
    df = pd.read_csv(StringIO("\n".join(lines[start:])))
    return df, meta

def _read_json(path):
    js = json.load(open(path))
    par = js["properties"]["parameter"]
    df = pd.DataFrame(par)
    df.index.name = "key"
    meta = {"elevation": js.get("geometry", {}).get("coordinates", [None, None, None])[2],
            "units": {k: v.get("units") for k, v in js.get("parameters", {}).items()}}
    return df.reset_index(), meta

def read_power(path, kind):
    """kind = 'hourly' or 'daily'. Returns DataFrame indexed by timestamp (as given by the file) and meta."""
    path = str(path)
    df, meta = (_read_json(path) if path.endswith(".json") else _read_csv(path))
    df = df.replace(-999.0, np.nan).replace(-999, np.nan)
    if "key" in df:                          # JSON: key = YYYYMMDDHH or YYYYMMDD
        fmt = "%Y%m%d%H" if kind == "hourly" else "%Y%m%d"
        idx = pd.to_datetime(df.pop("key").astype(str), format=fmt)
    elif "DOY" in df:
        idx = pd.to_datetime(df["YEAR"].astype(int).astype(str), format="%Y") + pd.to_timedelta(df["DOY"] - 1, unit="D")
        df = df.drop(columns=["YEAR", "DOY"])
    else:
        cols = dict(year=df.pop("YEAR"), month=df.pop("MO"), day=df.pop("DY"))
        if kind == "hourly":
            cols["hour"] = df.pop("HR")
        idx = pd.to_datetime(pd.DataFrame(cols))
    df.index = idx
    # Irradiance to W/m2 (hour means) for hourly data: the Agriculture community gives MJ/hr per m2,
    # the Renewable Energy community kWh/m2 per hour. Daily irradiance is left as given (paddy_water converts).
    if kind == "hourly":
        for c, unit in (meta.get("units") or {}).items():
            if c in df and c.startswith(("ALLSKY_SFC_SW", "CLRSKY_SFC_SW")) and unit:
                if "MJ" in unit: df[c] = df[c] * 1e6 / 3600
                elif "kW" in unit: df[c] = df[c] * 1000
        meta["irradiance_converted_to_W_m2"] = True
    return df.sort_index(), meta
