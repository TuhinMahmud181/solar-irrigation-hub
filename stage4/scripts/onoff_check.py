"""Pump on/off check of a stage 4 design: one weather year, design fixed, pump on/off as binaries (MILP, 60 s limit,
0.5% gap). Usage: python3 onoff_check.py TAG DESIGN YEAR  (TAG e.g. p30_R0, DESIGN RP or EV). Writes results/onoff/."""
import time, json, sys
from common4 import year_data, RES
from model4 import build, sub_model, DESIGN
from bend4 import details
from pyomo.contrib.appsi.solvers import Highs
tag, dn, y = sys.argv[1], sys.argv[2], int(sys.argv[3])
import os
SRC = os.environ.get("SRC_RES"); from pathlib import Path
S = json.load(open((Path(SRC) if SRC else RES) / f"{tag}_summary.json")); x = dict(S["designs"][dn]["design"])
import os
if os.environ.get("CG_OVERRIDE"): x["CG"] = float(os.environ["CG_OVERRIDE"]); dn = dn + "_CG" + os.environ["CG_OVERRIDE"]
h, w = year_data(y); t0 = time.time()
m = sub_model(build(h, w, S["pump_kw"], regime=S["regime"], relax_u=False, relax_z=True))
for k in DESIGN: m.xp[k] = x[k]
s = Highs(); s.config.load_solution = False; s.config.time_limit = float(os.environ.get("TLIM", "60")); s.config.mip_gap = 0.005
if os.environ.get("HEUR"): s.highs_options = {"mip_heuristic_effort": float(os.environ["HEUR"])}
r = s.solve(m); r.solution_loader.load_vars()
o = dict(year=y, Q=r.best_feasible_objective, bound=r.best_objective_bound, status=r.termination_condition.name, t=time.time() - t0, **details(m))
(RES / "onoff").mkdir(exist_ok=True); json.dump(o, open(RES / "onoff" / f"{tag}_{dn}_{y}{os.environ.get('SUFFIX','')}.json", "w"), default=float)
print(y, o["status"], round(o["Q"], 1), round(o["bound"], 1), round(o["unmet_prep_m3"], 1), flush=True)
