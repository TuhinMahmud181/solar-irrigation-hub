"""Stage 4 shared pieces: weather-year data, the average (expected-value) year, build costs of a design."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "stage3" / "scripts"))
import numpy as np, pandas as pd                       # noqa: E402
import env5  # noqa: E402,F401  stage 5 switches
from params3 import STAGE1, PUMP, BAT, COST, GRID, MILL, COLD, WATER3, SITE   # noqa: E402,F401
from base_model import annual_cost_coeffs             # noqa: E402
_V2 = __import__("os").environ.get("COSTSET", "v1") == "v2"
RES, FIG, REP = ROOT / ("results_v2" if _V2 else "results"), ROOT / ("figures_v2" if _V2 else "figures"), ROOT / "report"
YEARS = list(range(2001, 2026))
UB = dict(Cpv=800.0, Eb=600.0, Pb=300.0, CM=MILL["cap_max"], CC=COLD["cap_max"], CG=GRID["cap_max"])

def ann(capex, life): return capex * (__import__("params3").crf(life) + COST["om_frac"])

_H = _W = None
def _raw():
    global _H, _W
    if _H is None:
        _H = pd.read_csv(STAGE1 / "pv_hourly_per_kWp.csv.gz", index_col=0, parse_dates=True)[["g_kw_per_kwp", "t_air"]]
        _W = pd.read_csv(STAGE1 / "paddy_daily.csv.gz", index_col=0, parse_dates=True)
    return _H, _W

def year_data(year):
    H, W = _raw()
    h = H[H.index.year == year]; w = W[W.index.year == year]
    h = h[~((h.index.month == 2) & (h.index.day == 29))]; w = w[~((w.index.month == 2) & (w.index.day == 29))]
    assert len(h) == 8760 and len(w) == 365, (year, len(h), len(w))
    return h, w

def ev_year(years=YEARS, label_year=2014):
    """Expected-value year: every random input replaced by its mean over the years for the same calendar hour or day
    (PV per kWp, air temperature, rain, crop ET, percolation, keep-up need). The crop calendar is fixed, so phase and
    season labels are the same in every year (to within one day in leap years)."""
    hs, ws = zip(*[year_data(y) for y in years])
    h0, w0 = year_data(label_year)
    h = h0.copy(); w = w0.copy()
    for c in ("g_kw_per_kwp", "t_air"):
        h[c] = np.mean([x[c].to_numpy() for x in hs], axis=0)
    num = [c for c in w0.columns if pd.api.types.is_numeric_dtype(w0[c]) and c not in ("day_in_field",)]
    for c in num:
        w[c] = np.nanmean([x[c].to_numpy(dtype=float) for x in ws], axis=0)
    # calendar labels come from the label year; they agree with every other year except one day at boro harvest
    # in leap years (29 Feb is dropped, so the fixed-length season ends a calendar day earlier)
    return h, w

def capex_terms(pr):
    cc = annual_cost_coeffs(pr)
    lin = dict(Cpv=cc["pv"], Eb=cc["bat_e"], Pb=cc["bat_p"], CM=ann(MILL["capex_per_tph"], MILL["life"]),
               CC=ann(COLD["capex_per_t"], COLD["life"]), CG=ann(GRID["conn_per_kw"], GRID["life"]))
    fix = dict(zM=ann(MILL["capex_fixed"], MILL["life"]), zC=ann(COLD["capex_fixed"], COLD["life"]),
               zG=ann(GRID["conn_fixed"], GRID["life"]))
    return cc["pump"], lin, fix

def capex_value(pr, x, z):
    p, lin, fix = capex_terms(pr)
    return p + sum(lin[k] * x[k] for k in lin) + sum(fix[k] * z[k] for k in fix)
