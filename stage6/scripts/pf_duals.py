"""marginal values of battery energy and pond water in the perfect-foresight operation of each year.
For one design and year, solves the full-year LP (pump relaxed) and saves, per hour, the value of one more kWh in the
battery (from the duals of the battery balance) and, per day, the value of one more mm in the pond (pond balance).
Usage: COSTSET=v2 NO_COLD=1 [BUY_MULT=..] python3 pf_duals.py TAG YEAR"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "stage4" / "scripts"))
import numpy as np
from pyomo.contrib.appsi.solvers import Highs
from common4 import year_data
from model4 import build, sub_model, DESIGN
tag, year = sys.argv[1], int(sys.argv[2])
S = json.load(open(ROOT / "stage4" / "results_v2" / f"{tag}_summary.json")); x = S["designs"]["RP"]["design"]
h, w = year_data(year)
m = sub_model(build(h, w, S["pump_kw"], regime=S["regime"], relax_u=True, relax_z=True))
for k in DESIGN: m.xp[k] = x[k]
s = Highs(); s.config.load_solution = False
r = s.solve(m); r.solution_loader.load_vars()
du = r.solution_loader.get_duals()
T, D = 8760, 365
vb = np.array([du.get(m.socdyn[t], 0.0) for t in range(T)])
vp = np.array([du.get(m.pond[d], 0.0) if d in m.pond else 0.0 for d in range(D)])
np.savez(ROOT / "stage6" / "rolling" / "r8" / f"duals_{tag}_{year}.npz", soc=vb, pond=vp)
print(tag, year, "soc dual range", vb.min().round(4), vb.max().round(4), "mean", vb.mean().round(4), "| pond", vp.min().round(2), vp.max().round(2), vp.mean().round(3))
