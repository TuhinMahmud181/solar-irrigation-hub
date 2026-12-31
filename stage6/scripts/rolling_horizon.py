"""rolling-horizon check of perfect foresight.
For a fixed design and one weather year, hourly operation is re-planned every day over a short look-ahead window
(weather known only inside the window), the first day is committed, and the window rolls forward one day.
The result is compared with the perfect-foresight operation of the same year (one LP over 8,760 h, model4).
The window model repeats the model4 operating constraints for a design without a cold room (R0 or R1).
Pump status is relaxed in both runs, as in the design step. The initial battery charge and paddy stock are taken
from the perfect-foresight solution; the year end is left free in the rolling run (no cyclic condition).
Usage: COSTSET=v2 NO_COLD=1 [BUY_MULT=..] python3 rolling_horizon.py TAG YEAR [WINDOW_DAYS]
TAG: p30_R0 or p30_R1_b832 (stage 4 results_v2 summary, RP design)."""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "stage4" / "scripts"))
import numpy as np
import pyomo.environ as pe
from pyomo.contrib.appsi.solvers import Highs
from common4 import year_data
import model4
from model4 import build, sub_model, DESIGN, WATER3, GRID, MILL, BAT, ETA_INV
from bend4 import details

tag, year = sys.argv[1], int(sys.argv[2]); WD = int(sys.argv[3]) if len(sys.argv) > 3 else 2
import os
TV = os.environ.get("TV", "none")          # end-of-window treatment: none | dual (value battery and pond) | floor (battery charge kept)
SF = float(os.environ.get("STOCK", "0.95"))
TVS = float(os.environ.get("TVSCALE", "1"))   # scales the battery and pond end values (sensitivity)  # paddy left in store valued at SF times the net value of milling it later
S = json.load(open(ROOT / "stage4" / "results_v2" / f"{tag}_summary.json"))
x = dict(S["designs"]["RP"]["design"]); assert x["CC"] < 1e-6, "cold room built: not covered"
h, w = year_data(year); t0 = time.time()
m = sub_model(build(h, w, S["pump_kw"], regime=S["regime"], relax_u=True, relax_z=True))
for k in DESIGN: m.xp[k] = x[k]
s = Highs(); s.config.load_solution = False
r = s.solve(m); r.solution_loader.load_vars()
pf = dict(oper=float(pe.value(m.oper)), **details(m))
X = m._x; T = len(X["g"]); D = T // 24
c, p0, pr, A10 = X["c"], X["p0"], X["pr"], X["A10"]
from base_model import pump_coeffs
pmin = pump_coeffs(pr)[2]
phase, drained, need, rain, etc, sp = X["phase"], X["drained"], X["need_fixed"], X["rain"], X["etc"], X["sp"]
season = w["season"].to_numpy(); offer = X["dd"]["offer"]; wstart = set(X["dd"]["window_start"])
TI = set(m.TI); TM = set(m.TM); flexible = X["flexible"]
g = X["g"] * x["Cpv"] * ETA_INV
PEN = model4.PEN_MULT * WATER3["short_penalty"]
buy = GRID["buyback"] if S["regime"] == "R1" else 0.0
mill_margin = MILL["fee"] - MILL["var_cost"]
STOCK_VAL = SF * (mill_margin - buy * MILL["e_kwh_per_t"])   # USD per t: net value of milling it later, discounted
if TV == "dual":   # marginal values from the perfect-foresight runs of the OTHER 24 years (calendar-hour / calendar-day means)
    R8 = ROOT / "stage6" / "rolling" / "r8"
    oth = [np.load(R8 / f"duals_{tag}_{yy}.npz") for yy in range(2001, 2026) if yy != year]
    VB = -np.mean([o["soc"] for o in oth], axis=0); VP = -np.mean([o["pond"] for o in oth], axis=0)
    VB = TVS * np.clip(VB, 0, None); VP = TVS * np.clip(VP, 0, None)

V = lambda e: (pe.value(e, exception=False) or 0.0)
state = dict(soc=pe.value(m.soc[0]), S=pe.value(m.S[0]), h=None)
sol = {k: {} for k in ("Pp", "u", "ch", "dis", "curt", "soc", "exp", "M", "S", "acc", "h", "spill", "short", "dry", "unmet")}

def window(k, k1):
    H = list(range(24 * k, 24 * k1)); Dw = list(range(k, k1))
    b = pe.ConcreteModel(); nn = pe.NonNegativeReals
    hi = [t for t in H if t in TI]; hm = [t for t in H if t in TM]
    b.Pp = pe.Var(hi, within=nn); b.u = pe.Var(hi, bounds=(0, 1))
    b.ch = pe.Var(H, within=nn, bounds=(0, x["Pb"])); b.dis = pe.Var(H, within=nn, bounds=(0, x["Pb"]))
    b.curt = pe.Var(H, within=nn); b.exp = pe.Var(H, within=nn, bounds=(0, x["CG"] if buy > 0 or S["regime"] == "R1" else 0))
    Hs = H + [H[-1] + 1]
    b.soc = pe.Var(Hs, within=nn, bounds=(0, x["Eb"])); b.S = pe.Var(Hs, within=nn, bounds=(0, MILL["stock_max"]))
    b.M = pe.Var(hm, within=nn, bounds=(0, x["CM"]))
    b.acc = pe.Var(Dw, within=nn); b.h = pe.Var(Dw, bounds=(0, WATER3["h_bund"]))
    b.spill = pe.Var(Dw, within=nn); b.short = pe.Var(Dw, within=nn); b.dry = pe.Var(Dw, within=nn); b.unmet = pe.Var(Dw, within=nn)
    b.soc[H[0]].fix(state["soc"])
    if k in wstart: b.S[H[0]].fix(0.0)
    else: b.S[H[0]].fix(state["S"])
    Pp = lambda t: b.Pp[t] if t in TI else 0.0
    Pm = lambda t: MILL["e_kwh_per_t"] * b.M[t] if t in TM else 0.0
    b.bal = pe.Constraint(H, rule=lambda b, t: float(g[t]) + b.dis[t] == Pp(t) + b.ch[t] + b.curt[t] + b.exp[t] + Pm(t))
    b.pmax = pe.Constraint(hi, rule=lambda b, t: b.Pp[t] <= pr * b.u[t])
    b.pmin = pe.Constraint(hi, rule=lambda b, t: b.Pp[t] >= pmin * b.u[t])
    if GRID["irrigation_priority"]:
        b.prio = pe.Constraint(hi, rule=lambda b, t: b.exp[t] <= GRID["cap_max"] * (1 - b.u[t]))
    Q = lambda t: c * (b.Pp[t] - p0 * b.u[t])
    vol = lambda d: sum(Q(t) for t in range(24 * d, 24 * d + 24) if t in TI)
    def water(b, d):
        if ((not flexible) or phase[d] == "prep") and need[d] > 0: return vol(d) + b.unmet[d] >= float(need[d])
        return pe.Constraint.Skip
    b.water = pe.Constraint(Dw, rule=water)
    def pond(b, d):
        if not flexible or phase[d] != "field": return pe.Constraint.Skip
        prev_field = d > 0 and phase[d - 1] == "field" and season[d - 1] == season[d]
        if not prev_field: hprev = WATER3["h_start"]
        elif d == k: hprev = state["h"]
        else: hprev = b.h[d - 1]
        return b.h[d] == hprev + vol(d) / A10 + rain[d] - etc[d] - sp[d] - b.spill[d] + b.dry[d]
    b.pond = pe.Constraint(Dw, rule=pond)
    b.hmin = pe.Constraint(Dw, rule=lambda b, d: b.h[d] + b.short[d] >= WATER3["h_min"] if (flexible and phase[d] == "field" and not drained[d]) else pe.Constraint.Skip)
    for d in Dw:
        if not (flexible and phase[d] == "field"): b.dry[d].fix(0)
    b.socdyn = pe.Constraint(H, rule=lambda b, t: b.soc[t + 1] == b.soc[t] + BAT["eta_ch"] * b.ch[t] - b.dis[t] / BAT["eta_dis"])
    b.accmax = pe.Constraint(Dw, rule=lambda b, d: b.acc[d] <= float(offer[d]))
    def sdyn(b, t):
        if (t + 1) // 24 in wstart and (t + 1) % 24 == 0 and (t + 1) <= H[-1]:
            return b.S[t + 1] == 0                               # store emptied at the start of a harvest window
        return b.S[t + 1] == b.S[t] + b.acc[t // 24] / 24.0 - (b.M[t] if t in TM else 0)
    b.sdyn = pe.Constraint(H, rule=sdyn)
    milled = sum(b.M[t] for t in hm)
    pen = PEN * (sum(b.short[d] for d in Dw) + sum(b.unmet[d] for d in Dw) / A10
                 + sum(b.dry[d] for d in Dw if phase[d] == "field" and not drained[d]))
    wcost = WATER3["water_cost"] * sum(Q(t) for t in hi)
    # paddy left in the store at the window end is valued just below the net value of milling it later, as an operator would
    # accept all paddy offered that the store can hold (otherwise the short window would refuse offers it cannot mill yet)
    term = STOCK_VAL * b.S[H[-1] + 1]
    if TV == "dual" and k1 < D:
        term = term + float(VB[H[-1]]) * b.soc[H[-1] + 1]
        dl = k1 - 1
        if flexible and phase[dl] == "field" and dl < D - 1 and phase[dl + 1] == "field" and season[dl + 1] == season[dl]:
            term = term + float(VP[dl + 1]) * b.h[dl]
    if TV == "floor" and k1 < D:
        b.socfloor = pe.Constraint(expr=b.soc[H[-1] + 1] >= state["soc"])
    b.obj = pe.Objective(expr=pen + wcost - buy * sum(b.exp[t] for t in H) - mill_margin * milled - term, sense=pe.minimize)
    rr = Highs(); rr.config.load_solution = False
    res = rr.solve(b); assert res.best_feasible_objective is not None, (k, res.termination_condition)
    res.solution_loader.load_vars()
    for t in range(24 * k, 24 * k + 24):                         # commit the first day
        for nm in ("ch", "dis", "curt", "soc", "exp", "S"): sol[nm][t] = V(getattr(b, nm)[t])
        if t in TI: sol["Pp"][t] = V(b.Pp[t]); sol["u"][t] = V(b.u[t])
        if t in TM: sol["M"][t] = V(b.M[t])
    for nm in ("acc", "h", "spill", "short", "dry", "unmet"): sol[nm][k] = V(getattr(b, nm)[k])
    state["soc"] = V(b.soc[24 * k + 24]); state["S"] = V(b.S[24 * k + 24]); state["h"] = V(b.h[k])

for k in range(D): window(k, min(D, k + WD))
# evaluate the committed schedule in the full-year model
for nm, vals in sol.items():
    v = getattr(m, nm)
    for i, val in vals.items():
        if i in v: v[i].value = val
rh = dict(oper=float(pe.value(m.oper)), soc_end=state["soc"], soc_start=pe.value(m.soc[0]), **details(m))
# the perfect-foresight year is cyclic (end state = start state); the rolling year starts from the same state but ends
# free, so its end-of-year paddy stock and battery charge are credited (or charged) against the start: paddy at the
# milling margin, battery energy at the export tariff (zero without a grid link)
S_end = V(m.S[T - 1]) if False else state["S"]
rh["S_start"], rh["S_end"] = pe.value(m.S[0]), S_end
rh["oper_adj"] = rh["oper"] - (mill_margin - buy * MILL["e_kwh_per_t"]) * (S_end - rh["S_start"]) - buy * BAT["eta_dis"] * (state["soc"] - rh["soc_start"])
out = dict(tag=tag, year=year, window_days=WD, commit_days=1, terminal=TV, stock_factor=SF, design=x, perfect_foresight=pf, rolling=rh, seconds=time.time() - t0)
dst = ROOT / "stage6" / "rolling" / "r8"; dst.mkdir(exist_ok=True)
json.dump(out, open(dst / (f"{tag}_{year}_w{WD}_{TV}" + (f"x{TVS:g}" if TVS != 1 else "") + f"_s{SF:g}.json"), "w"), indent=1, default=float)
print(f"{tag} {year} w{WD} {TV} s{SF:g}: PF {pf['oper']:.0f} RH {rh['oper']:.0f} gap {rh['oper']-pf['oper']:.0f} adj {rh['oper_adj']-pf['oper']:.0f} USD | unmet PF {pf['unmet_prep_m3']:.0f} RH {rh['unmet_prep_m3']:.0f} m3 | "
      f"export PF {pf['export_mwh']:.1f} RH {rh['export_mwh']:.1f} MWh | milled PF {pf['milled_t']:.0f} RH {rh['milled_t']:.0f} | {time.time()-t0:.0f}s", flush=True)
