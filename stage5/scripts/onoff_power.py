"""Pump power when on, for the rounded on/off schedule (theta = 1) of the strict net-metering design (stage 5 check).
Rebuilds the schedule exactly as onoff_round.py does for theta = 1, solves the LP and reports the pump power in the on-hours.
Usage: COSTSET=v2 NO_COLD=1 CG_MIN=30 python3 onoff_power.py SRC YEAR"""
import sys, json, os, math
from collections import defaultdict
import pyomo.environ as pe
from pyomo.contrib.appsi.solvers import Highs
from common4 import year_data, RES
from model4 import build, sub_model, DESIGN
src, y = sys.argv[1], int(sys.argv[2]); S = json.load(open(src)); x = S["design"]; pump, regime = S["pump_kw"], S["regime"]
h, w = year_data(y)
def model(relax):
    m = sub_model(build(h, w, pump, regime=regime, relax_u=relax, relax_z=True))
    for k in DESIGN: m.xp[k] = x[k]
    return m
def solve(m):
    s = Highs(); s.config.load_solution = False; s.config.time_limit = 300; r = s.solve(m); r.solution_loader.load_vars(); return r.best_feasible_objective
mr = model(True); solve(mr); pp = {t: pe.value(mr.Pp[t]) for t in mr.TI}
byday = defaultdict(list)
for t in mr.TI: byday[t // 24].append(t)
on = set()
for d, ts in byday.items():
    e = sum(pp[t] for t in ts); n = min(len(ts), math.ceil(e / pump - 1e-6)) if e > 1e-3 else 0
    on |= set(sorted(ts, key=lambda t: -pp[t])[:n])
m = model(False)
for t in m.TI: m.u[t].fix(1 if t in on else 0)
ub = solve(m); P = [pe.value(m.Pp[t]) for t in m.TI if t in on]
o = dict(year=y, ub=ub, on_hours=len(P), mean_kw=sum(P) / len(P), min_kw=min(P), max_kw=max(P),
         share_rated=sum(p >= 0.99 * pump for p in P) / len(P), share_ge_90=sum(p >= 0.9 * pump for p in P) / len(P))
od = RES / "onoff_power"; od.mkdir(parents=True, exist_ok=True); json.dump(o, open(od / f"R2_cgmin30_{y}.json", "w"))
print(json.dumps(o), flush=True)
