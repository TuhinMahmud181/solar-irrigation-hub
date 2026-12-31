"""On/off pump check by rounding (stage 5). For a fixed design and one weather year: solve the yearly LP with the
pump relaxed (a valid lower bound on the on/off operating cost), then round the hourly pump schedule (each day the
pump runs in the hours where the relaxed pump drew most power, as many hours as the relaxed daily pump energy
needs at a share theta of rated power), fix it and solve the remaining LP
(a feasible on/off schedule, so an upper bound). Best of theta = 0.2 ... 0.8 is kept.
Usage: python3 onoff_round.py SRC KEY YEAR   SRC = path of a stage 4 summary or stage 5 result json, KEY = RP or -"""
import sys, json, os, time
import pyomo.environ as pe
from pyomo.contrib.appsi.solvers import Highs
from common4 import year_data, RES
from model4 import build, sub_model, DESIGN
from bend4 import details

src, key, y = sys.argv[1], sys.argv[2], int(sys.argv[3])
S = json.load(open(src)); x = S["designs"][key]["design"] if key != "-" else S["design"]
if os.environ.get("CG_OVERRIDE"): x = dict(x); x["CG"] = float(os.environ["CG_OVERRIDE"])
pump, regime = S["pump_kw"], S["regime"]
h, w = year_data(y); t0 = time.time()
def model(relax):
    m = sub_model(build(h, w, pump, regime=regime, relax_u=relax, relax_z=True))
    for k in DESIGN: m.xp[k] = x[k]
    return m
def solve(m):
    s = Highs(); s.config.load_solution = False; s.config.time_limit = 300; r = s.solve(m)
    ok = r.termination_condition.name == "optimal"
    if ok: r.solution_loader.load_vars()
    return ok, (r.best_feasible_objective if ok else None)
mr = model(True); ok, lb = solve(mr); assert ok
pp = {t: pe.value(mr.Pp[t]) for t in mr.TI}
best = None
import math
from collections import defaultdict
byday = defaultdict(list)
for t in mr.TI: byday[t // 24].append(t)
for th in (1.0, 0.9, 0.8, 0.7):          # on-hours per day = relaxed pump energy / (th * rated power), rounded up
    on = set()
    for d, ts in byday.items():
        e = sum(pp[t] for t in ts); n = min(len(ts), math.ceil(e / (th * pump) - 1e-6)) if e > 1e-3 else 0
        on |= set(sorted(ts, key=lambda t: -pp[t])[:n])   # the hours where the relaxed pump drew most power
    m = model(False)
    for t in m.TI: m.u[t].fix(1 if t in on else 0)
    ok, ub = solve(m)
    if ok and (best is None or ub < best[0]): best = (ub, th, details(m))
o = dict(year=y, src=os.path.basename(src), key=key, lb=lb, ub=best[0] if best else None, theta=best[1] if best else None,
         lb_det=details(mr), **(best[2] if best else {}), t=time.time() - t0)
od = RES / "onoff_round"; od.mkdir(parents=True, exist_ok=True)
name = f"{os.path.basename(src).replace('_summary.json','').replace('.json','')}_{key.replace('-','D')}{os.environ.get('SUFFIX','')}_{y}.json"
json.dump(o, open(od / name, "w"), default=float)
print(y, round(lb, 1), None if not best else round(best[0], 1), best and best[1], round(o.get("unmet_prep_m3", -1), 1), f"{o['t']:.0f}s", flush=True)
