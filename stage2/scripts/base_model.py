"""Stage 2 base model: pump choice + PV + battery sizing with hourly dispatch for one year (Pyomo MILP, HiGHS).
Water need is a hard daily volume from stage 1 (rule-based net irrigation / application efficiency).
Pump choice is made by solving one MILP per catalogue pump and taking the cheapest (exactly equivalent to the
sum(y_k)=1 superstructure, but with ~K times fewer binaries per solve)."""
import numpy as np, pandas as pd
import pyomo.environ as pe
from params import SITE, RHO_G_KWH, PUMP, BAT, COST, ETA_INV, crf

def pump_coeffs(pr):
    p0 = PUMP["p0_frac"] * pr
    c = PUMP["eta_rated"] * pr / (RHO_G_KWH * SITE["head_m"] * (pr - p0))   # m3/h per kW above p0
    return c, p0, PUMP["pmin_frac"] * pr

def annual_cost_coeffs(pr):
    return dict(pv=COST["pv_per_kwp"] * (crf(COST["life"]["pv"]) + COST["om_frac"]),
                bat_e=COST["bat_per_kwh"] * (crf(COST["life"]["bat"]) + COST["om_frac"]),
                bat_p=COST["bat_per_kw"] * (crf(COST["life"]["bat"]) + COST["om_frac"]),
                pump=(COST["pump_fixed"] + COST["pump_per_kw"] * pr) * (crf(COST["life"]["pump"]) + COST["om_frac"]))

def build(g, vday, pr, allow_battery=True):
    """g: hourly PV kW/kWp (8760), vday: daily water need m3 (365), pr: pump rated kW."""
    T, D = len(g), len(vday)
    c, p0, pmin = pump_coeffs(pr)
    cc = annual_cost_coeffs(pr)
    m = pe.ConcreteModel()
    m.T = pe.RangeSet(0, T - 1); m.D = pe.RangeSet(0, D - 1)
    irr_hours = [t for t in range(T) if vday[t // 24] > 0]
    m.TI = pe.Set(initialize=irr_hours)
    m.Cpv = pe.Var(within=pe.NonNegativeReals)
    m.Eb = pe.Var(within=pe.NonNegativeReals, bounds=(0, None if allow_battery else 0))
    m.Pb = pe.Var(within=pe.NonNegativeReals, bounds=(0, None if allow_battery else 0))
    m.Pp = pe.Var(m.TI, within=pe.NonNegativeReals)
    m.u = pe.Var(m.TI, within=pe.Binary)
    m.ch = pe.Var(m.T, within=pe.NonNegativeReals); m.dis = pe.Var(m.T, within=pe.NonNegativeReals)
    m.curt = pe.Var(m.T, within=pe.NonNegativeReals); m.soc = pe.Var(m.T, within=pe.NonNegativeReals)
    pump = lambda t: m.Pp[t] if t in m.TI else 0.0
    m.bal = pe.Constraint(m.T, rule=lambda m, t: m.Cpv * ETA_INV * float(g[t]) + m.dis[t] == pump(t) + m.ch[t] + m.curt[t])
    m.pmax = pe.Constraint(m.TI, rule=lambda m, t: m.Pp[t] <= pr * m.u[t])
    m.pmin = pe.Constraint(m.TI, rule=lambda m, t: m.Pp[t] >= pmin * m.u[t])
    def water(m, d):
        hrs = [t for t in range(24 * d, 24 * d + 24) if t in m.TI]
        if not hrs: return pe.Constraint.Skip
        return sum(c * (m.Pp[t] - p0 * m.u[t]) for t in hrs) >= float(vday[d])
    m.water = pe.Constraint(m.D, rule=water)
    s0 = BAT["soc0_frac"]
    m.socdyn = pe.Constraint(m.T, rule=lambda m, t: m.soc[(t + 1) % T] == m.soc[t] + BAT["eta_ch"] * m.ch[t] - m.dis[t] / BAT["eta_dis"])
    m.socmax = pe.Constraint(m.T, rule=lambda m, t: m.soc[t] <= m.Eb)
    m.chmax = pe.Constraint(m.T, rule=lambda m, t: m.ch[t] <= m.Pb)
    m.dismax = pe.Constraint(m.T, rule=lambda m, t: m.dis[t] <= m.Pb)
    m.obj = pe.Objective(expr=cc["pv"] * m.Cpv + cc["bat_e"] * m.Eb + cc["bat_p"] * m.Pb + cc["pump"], sense=pe.minimize)
    m._info = dict(c=c, p0=p0, pmin=pmin, cc=cc, pr=pr)
    return m

def solve(m, gap=0.01, tlim=90):
    from pyomo.contrib.appsi.solvers import Highs
    sol = Highs()
    sol.config.mip_gap = gap; sol.config.time_limit = tlim; sol.config.load_solution = False
    res = sol.solve(m)
    ok = res.termination_condition.name in ("optimal", "maxTimeLimit") and res.best_feasible_objective is not None
    if ok: res.solution_loader.load_vars()
    return ok, res

def extract(m, g):
    T = len(g); i = m._info
    pp = np.array([pe.value(m.Pp[t]) if t in m.TI else 0.0 for t in range(T)])
    u = np.array([round(pe.value(m.u[t])) if t in m.TI else 0 for t in range(T)])
    df = pd.DataFrame({"pv_avail_kw": pe.value(m.Cpv) * ETA_INV * g, "pump_kw": pp, "pump_on": u,
                       "q_m3h": np.where(u > 0, i["c"] * (pp - i["p0"]), 0.0),
                       "ch_kw": [pe.value(m.ch[t]) for t in range(T)], "dis_kw": [pe.value(m.dis[t]) for t in range(T)],
                       "curt_kw": [pe.value(m.curt[t]) for t in range(T)], "soc_kwh": [pe.value(m.soc[t]) for t in range(T)]})
    return df
