"""daily UTC/local alignment. NASA POWER daily values were requested in UTC, so each covers 06:00-06:00
local time (18 h of its local day, 6 h of the next). As a bound on this offset, every weather-derived daily input
(ET0, rain, effective rain, crop ET, land-preparation need) is moved one whole day later and each year is re-operated
with the design fixed (perfect foresight, pump relaxed). Usage: COSTSET=v2 NO_COLD=1 [BUY_MULT=..] python3 daily_shift_check.py TAG"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "stage4" / "scripts"))
import numpy as np, pyomo.environ as pe
from pyomo.contrib.appsi.solvers import Highs
from common4 import year_data
from model4 import build, sub_model, DESIGN
from bend4 import details
tag = sys.argv[1]; A = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0   # weight moved from the previous UTC day (1 = whole-day shift; 0.25 = 6 h of 24)
S = json.load(open(ROOT / "stage4" / "results_v2" / f"{tag}_summary.json")); x = S["designs"]["RP"]["design"]
def run(h, w):
    m = sub_model(build(h, w, S["pump_kw"], regime=S["regime"], relax_u=True, relax_z=True))
    for k in DESIGN: m.xp[k] = x[k]
    s = Highs(); s.config.load_solution = False; r = s.solve(m); r.solution_loader.load_vars()
    return dict(oper=float(pe.value(m.oper)), **details(m))
def shifted(w):
    v = w.copy()
    for c in ("ET0", "rain", "rain_eff"):
        v[c] = (1 - A) * w[c] + A * w[c].shift(1).fillna(w[c].iloc[0])
    v["ETc"] = v["Kc"] * v["ET0"]
    prep = (w["phase"] == "prep").to_numpy(); both = prep & np.roll(prep, 1); both[0] = False
    for c in ("irr_keepup", "irr_net"):
        a = w[c].to_numpy().copy(); prev = w[c].to_numpy()[np.roll(np.arange(len(w)), 1)]; a[both] = (1 - A) * a[both] + A * prev[both]; v[c] = a
    return v
out = {}
for y in range(2001, 2026):
    h, w = year_data(y)
    a = run(h, w); b = run(h, shifted(w)); out[y] = dict(base=a, shifted=b)
    print(f"{tag} {y}: oper {a['oper']:.0f} -> {b['oper']:.0f} ({b['oper']-a['oper']:+.0f}) unmet {a['unmet_prep_m3']:.0f}->{b['unmet_prep_m3']:.0f} pumped {a['pumped_m3']:.0f}->{b['pumped_m3']:.0f}", flush=True)
d = np.array([out[y]["shifted"]["oper"] - out[y]["base"]["oper"] for y in out])
u = np.array([out[y]["shifted"]["unmet_prep_m3"] - out[y]["base"]["unmet_prep_m3"] for y in out])
print(f"{tag} a={A:g} MEAN oper change {d.mean():+.0f} USD/yr (range {d.min():+.0f} to {d.max():+.0f}); mean unmet change {u.mean():+.1f} m3")
json.dump(out, open(ROOT / "stage6" / "rolling" / "r8" / f"dailyshift_{tag}_a{A:g}.json", "w"), indent=1, default=float)
