"""Stage 4 copy of the stage 3 superstructure model (one weather year, full 8,760 h), with three changes for the
stochastic runs: pump on/off (relax_u) and build decisions (relax_z) can be relaxed separately; prep-day water
has a penalised shortfall slack so every design is feasible in every year; and sub_model() turns it into the
second-stage problem of one year for a given design.

Original stage 3 docstring: Stage 3 superstructure MILP (one weather year, full 8,760 h): pump choice, PV, battery, flexible paddy ponding,
rice mill with paddy stock, cold room with linear thermal model and product stock, grid link under regime R0/R1/R2.
Cold-room thermal state is written as stored cooling E = c_th*C_C*(T_max - T) so the model stays linear in C_C."""
import numpy as np, pandas as pd
import pyomo.environ as pe
from params3 import SITE, RHO_G_KWH, PUMP, BAT, COST, ETA_INV, crf, WATER3, GRID, MILL, COLD
from base_model import pump_coeffs, annual_cost_coeffs
import os, env5
PEN_MULT = float(os.environ.get("PEN_MULT", "1"))   # sensitivity: multiplies the water shortfall penalty
COLD_DEFICIT_USD_PER_KWH = 5.0   # penalty per kWh of cooling the room fails to supply (product at risk) PLACEHOLDER

def ann(capex, life): return capex * (crf(life) + COST["om_frac"])

def hold_level_need(w, drained, level):
    """Net irrigation (mm/d) of a fixed schedule that refills the pond to `level` mm on every field day before draining,
    with rain carried over up to the bund. Land-preparation days keep their stage 1 need."""
    need = w["irr_keepup"].to_numpy(dtype=float).copy(); h = 0.0
    rain, etc, sp = w["rain"].fillna(0).to_numpy(), w["ETc"].fillna(0).to_numpy(), w["SP"].to_numpy()
    for d, ph in enumerate(w["phase"].to_numpy()):
        if ph == "prep": h = WATER3["h_start"]
        elif ph == "field":
            h = min(WATER3["h_bund"], h + rain[d] - etc[d] - sp[d])
            need[d] = 0.0 if drained[d] else max(0.0, level - h)
            h = max(h, 0.0) if drained[d] else max(h, level)
        else: need[d] = 0.0; h = 0.0
    return need

def prep_data(g_df, w):
    """g_df hourly (365*24) with g_kw_per_kwp, t_air; w daily (365) stage 1 table."""
    D = len(w); dates = w.index
    md = dates.strftime("%m-%d")
    # mill offers
    offer = np.zeros(D); window_start = []
    from paddy_cfg import harvest_dates
    for s, hd in harvest_dates(dates[0].year).items():
        i0 = int((hd - dates[0]).days)
        if 0 <= i0 < D:
            window_start.append(i0)
            offer[i0:i0 + MILL["window_days"]] += MILL["supply"][s] / MILL["window_days"]
    # cold room calendar
    s0, s1 = COLD["season"]; ins = (md >= s0) & (md <= s1)
    load = ins & (md <= COLD["load_end"])
    wd0, wd1 = COLD["withdraw"]
    r = np.ones(D)
    i_w0 = np.where(md == wd0)[0][0]; i_w1 = np.where(md == wd1)[0][0]
    r[i_w0:i_w1 + 1] = np.linspace(1, 0, i_w1 - i_w0 + 1); r[~ins] = 0; r[md > wd1] = 0
    Te = COLD["T_min"] - COLD["dT_evap"] + 273.15
    Tc = g_df["t_air"].to_numpy() + COLD["dT_cond"] + 273.15
    cop = COLD["carnot_frac"] * Te / np.maximum(Tc - Te, 5.0)
    return dict(offer=offer, window_start=window_start, cold_in=ins, cold_load=load, keep=r, cop=cop)

def build(g_df, w, pr, regime="R0", flexible=None, processes=True, relax=False, force=False, relax_u=None, relax_z=None):
    flexible = env5.FLEX if flexible is None else flexible
    relax_u = relax if relax_u is None else relax_u; relax_z = relax if relax_z is None else relax_z
    g = g_df["g_kw_per_kwp"].to_numpy(); tair = g_df["t_air"].to_numpy()
    T, D = len(g), len(w); dd = prep_data(g_df, w)
    c, p0, pmin = pump_coeffs(pr); cc = annual_cost_coeffs(pr)
    A10 = SITE["area_ha"] * 10.0 / SITE["eta_app"]          # m3 per mm of net depth
    phase = w["phase"].to_numpy(); season = w["season"].to_numpy(); dif = w["day_in_field"].to_numpy()
    Lseason = {"boro": 105, "aman": 110}
    drained = np.array([phase[d] == "field" and dif[d] >= Lseason[season[d]] - 10 for d in range(D)])
    need_fixed = w["irr_keepup"].to_numpy() * A10           # m3/d (F0 and prep days)
    level = WATER3["h_min"] if env5.FIXED_LEVEL is None else env5.FIXED_LEVEL
    if not flexible and level != 50.0:                      # irr_keepup already is the 50 mm schedule
        need_fixed = hold_level_need(w, drained, level) * A10
    pump_day = np.array([(phase[d] == "prep") or (phase[d] == "field" and not drained[d]) for d in range(D)])
    if not flexible: pump_day = need_fixed > 0

    m = pe.ConcreteModel()
    m.T = pe.RangeSet(0, T - 1); m.D = pe.RangeSet(0, D - 1)
    TI = [t for t in range(T) if pump_day[t // 24]]; m.TI = pe.Set(initialize=TI)
    nn = pe.NonNegativeReals
    m.Cpv = pe.Var(within=nn); m.Eb = pe.Var(within=nn); m.Pb = pe.Var(within=nn)
    m.Pp = pe.Var(m.TI, within=nn); m.u = pe.Var(m.TI, bounds=(0, 1), within=pe.UnitInterval if relax_u else pe.Binary)
    m.ch = pe.Var(m.T, within=nn); m.dis = pe.Var(m.T, within=nn); m.curt = pe.Var(m.T, within=nn); m.soc = pe.Var(m.T, within=nn)
    use_grid = regime in ("R1", "R2"); use_imp = regime == "R2"
    m.exp = pe.Var(m.T, within=nn, bounds=(0, None if use_grid else 0))
    m.imp = pe.Var(m.T, within=nn, bounds=(0, None if use_imp else 0))
    m.CG = pe.Var(within=nn, bounds=(0, GRID["cap_max"] if use_grid else 0))
    m.zG = pe.Var(bounds=(0, 1 if use_grid else 0), within=pe.UnitInterval if relax_z else pe.Binary)
    # --- processes
    proc = processes
    cold_on = proc and not os.environ.get("NO_COLD")       # NO_COLD=1 leaves the cold room out (saves memory)
    m.zM = pe.Var(bounds=(0, 1 if proc else 0), within=pe.UnitInterval if relax_z else pe.Binary)
    m.CM = pe.Var(within=nn, bounds=(0, MILL["cap_max"] if proc else 0))
    m.zC = pe.Var(bounds=(0, 1 if cold_on else 0), within=pe.UnitInterval if relax_z else pe.Binary)
    m.CC = pe.Var(within=nn, bounds=(0, COLD["cap_max"] if cold_on else 0))
    mill_h = [t for t in range(T) if MILL["hours"][0] <= t % 24 < MILL["hours"][1]]
    m.TM = pe.Set(initialize=mill_h if proc else [])
    m.M = pe.Var(m.TM, within=nn)                           # t paddy milled per hour
    m.S = pe.Var(m.T, within=nn, bounds=(0, MILL["stock_max"]))
    m.acc = pe.Var(m.D, within=nn)                          # t accepted per day
    cold_h = [t for t in range(T) if dd["cold_in"][t // 24]] if cold_on else []
    m.TC = pe.Set(initialize=cold_h)
    m.Pc = pe.Var(m.TC, within=nn); m.E = pe.Var(m.TC, within=nn)
    m.W = pe.Var(m.D, within=nn); m.L = pe.Var(m.D, within=nn); m.Wpk = pe.Var(within=nn)
    # --- water (daily ponding)
    m.h = pe.Var(m.D, bounds=(0, WATER3["h_bund"])); m.spill = pe.Var(m.D, within=nn); m.short = pe.Var(m.D, within=nn)
    m.dry = pe.Var(m.D, within=nn)                          # mm of field water need left unmet; charged once per mm (short is charged per mm and day)

    Pp = lambda t: m.Pp[t] if t in m.TI else 0.0
    Pm = lambda t: MILL["e_kwh_per_t"] * m.M[t] if t in m.TM else 0.0
    Pc = lambda t: m.Pc[t] if t in m.TC else 0.0
    m.bal = pe.Constraint(m.T, rule=lambda m, t: m.Cpv * ETA_INV * float(g[t]) + m.dis[t] + m.imp[t]
                          == Pp(t) + m.ch[t] + m.curt[t] + m.exp[t] + Pm(t) + Pc(t))
    m.pmax = pe.Constraint(m.TI, rule=lambda m, t: m.Pp[t] <= pr * m.u[t])
    m.pmin = pe.Constraint(m.TI, rule=lambda m, t: m.Pp[t] >= pmin * m.u[t])
    Q = lambda t: c * (m.Pp[t] - p0 * m.u[t])
    def vol(d): return sum(Q(t) for t in range(24 * d, 24 * d + 24) if t in m.TI)
    m.unmet = pe.Var(m.D, within=nn)                        # m3 of fixed-need water not delivered (penalised)
    def water(m, d):
        if (not flexible) or phase[d] == "prep":
            return vol(d) + m.unmet[d] >= float(need_fixed[d]) if need_fixed[d] > 0 else pe.Constraint.Skip
        return pe.Constraint.Skip
    m.water = pe.Constraint(m.D, rule=water)
    rain = w["rain"].fillna(0).to_numpy(); etc = w["ETc"].fillna(0).to_numpy(); sp = w["SP"].to_numpy()
    def pond(m, d):
        if not flexible or phase[d] != "field": return pe.Constraint.Skip
        prev_field = d > 0 and phase[d - 1] == "field" and season[d - 1] == season[d]
        hprev = m.h[d - 1] if prev_field else WATER3["h_start"]
        return m.h[d] == hprev + vol(d) / A10 + rain[d] - etc[d] - sp[d] - m.spill[d] + m.dry[d]
    m.pond = pe.Constraint(m.D, rule=pond)
    def hmin(m, d):
        if not flexible or phase[d] != "field" or drained[d]: return pe.Constraint.Skip
        return m.h[d] + m.short[d] >= WATER3["h_min"]
    m.hmin = pe.Constraint(m.D, rule=hmin)
    # battery
    m.socdyn = pe.Constraint(m.T, rule=lambda m, t: m.soc[(t + 1) % T] == m.soc[t] + BAT["eta_ch"] * m.ch[t] - m.dis[t] / BAT["eta_dis"])
    m.socmax = pe.Constraint(m.T, rule=lambda m, t: m.soc[t] <= m.Eb)
    m.chmax = pe.Constraint(m.T, rule=lambda m, t: m.ch[t] <= m.Pb)
    m.dismax = pe.Constraint(m.T, rule=lambda m, t: m.dis[t] <= m.Pb)
    # grid
    m.cgz = pe.Constraint(expr=m.CG <= GRID["cap_max"] * m.zG)
    m.link = pe.Constraint(m.T, rule=lambda m, t: m.exp[t] + m.imp[t] <= m.CG)      # one link, one direction at full rating
    if GRID["irrigation_priority"]:
        m.prio = pe.Constraint(m.TI, rule=lambda m, t: m.exp[t] <= GRID["cap_max"] * (1 - m.u[t]))
    # R2 net metering: the grid acts as an annual energy bank. Imports are allowed only up to exports over the year
    # (GRID["r2_net_zero"]); imported energy is netted against exports at the retail tariff, the rest earns the buyback.
    m.expoff = pe.Var(within=nn)
    # net metering nets every imported kWh against exports first (E_off = annual imports), so only the net surplus earns
    # the buyback; with E_off fixed this way, importing and exporting in the same hour earns nothing whatever the tariffs
    m.net1 = pe.Constraint(expr=m.expoff == sum(m.imp[t] for t in m.T))
    m.net2 = pe.Constraint(expr=m.expoff <= sum(m.exp[t] for t in m.T) if use_imp else m.expoff == 0)
    if use_imp and GRID["r2_net_zero"]:
        m.netzero = pe.Constraint(expr=sum(m.imp[t] for t in m.T) <= sum(m.exp[t] for t in m.T))
    # mill
    m.cmz = pe.Constraint(expr=m.CM <= MILL["cap_max"] * m.zM)
    m.mcap = pe.Constraint(m.TM, rule=lambda m, t: m.M[t] <= m.CM)
    m.accmax = pe.Constraint(m.D, rule=lambda m, d: m.acc[d] <= float(dd["offer"][d]) * (1 if proc else 0))
    m.sdyn = pe.Constraint(m.T, rule=lambda m, t: m.S[(t + 1) % T] == m.S[t] + m.acc[t // 24] / 24.0 - (m.M[t] if t in m.TM else 0))
    m.sreset = pe.Constraint(pe.Set(initialize=dd["window_start"]), rule=lambda m, d: m.S[24 * d] == 0)
    # cold room
    if cold_on:
        cin, cload, keep, cop = dd["cold_in"], dd["cold_load"], dd["keep"], dd["cop"]
        m.ccz = pe.Constraint(expr=m.CC <= COLD["cap_max"] * m.zC)
        m.wcap = pe.Constraint(m.D, rule=lambda m, d: m.W[d] <= m.CC)
        m.wsup = pe.Constraint(m.D, rule=lambda m, d: m.W[d] <= COLD["supply_t"] if cin[d] else m.W[d] == 0)
        m.ldef = pe.Constraint(m.D, rule=lambda m, d: m.L[d] == m.W[d] - (m.W[d - 1] if d > 0 else 0) if cload[d] else m.L[d] == 0)
        m.nodec = pe.Constraint(m.D, rule=lambda m, d: m.W[d] <= m.W[d - 1] if (d > 0 and cin[d] and not cload[d]) else pe.Constraint.Skip)
        last_load = int(np.where(cload)[0][-1])
        m.wpk = pe.Constraint(expr=m.Wpk == m.W[last_load])
        m.keep = pe.Constraint(m.D, rule=lambda m, d: m.W[d] >= float(keep[d]) * m.Wpk if (cin[d] and not cload[d]) else pe.Constraint.Skip)
        Emax = env5.COLD_BAND * COLD["c_th"] * (COLD["T_max"] - COLD["T_min"])
        tc = set(cold_h)
        m.emax = pe.Constraint(m.TC, rule=lambda m, t: m.E[t] <= Emax * m.CC)
        m.pcmax = pe.Constraint(m.TC, rule=lambda m, t: m.Pc[t] <= COLD["p_spec"] * m.CC)
        def edyn(m, t):
            if (t + 1) not in tc: return pe.Constraint.Skip
            d = t // 24
            return m.E[t + 1] == m.E[t] + float(cop[t]) * m.Pc[t] - COLD["ua"] * m.CC * float(tair[t] - COLD["T_max"]) \
                - (COLD["ua"] / COLD["c_th"]) * m.E[t] - COLD["q_resp"] * m.W[d] - COLD["field_heat"] * m.L[d] / 24.0 + m.hdef[t]
        m.hdef = pe.Var(m.TC, within=nn)                    # kWh of cooling the room could not supply (penalised)
        m.edyn = pe.Constraint(m.TC, rule=edyn)
        m.estart = pe.Constraint(expr=m.E[cold_h[0]] == 0)
    if not cold_on:                                        # no cold room: stock and loading are zero
        for d in m.D: m.W[d].fix(0); m.L[d].fix(0)
        m.Wpk.fix(0)
    if force and proc:                                     # test case: units forced in so their balances get exercised
        m.zM.fix(1); m.zC.fix(1); m.CC.setlb(100.0); m.CM.setlb(0.5)
    # objective (USD/yr)
    capex = cc["pv"] * m.Cpv + cc["bat_e"] * m.Eb + cc["bat_p"] * m.Pb + cc["pump"] \
        + ann(GRID["conn_fixed"], GRID["life"]) * m.zG + ann(GRID["conn_per_kw"], GRID["life"]) * m.CG \
        + ann(MILL["capex_fixed"], MILL["life"]) * m.zM + ann(MILL["capex_per_tph"], MILL["life"]) * m.CM \
        + ann(COLD["capex_fixed"], COLD["life"]) * m.zC + ann(COLD["capex_per_t"], COLD["life"]) * m.CC
    milled = sum(m.M[t] for t in m.TM)
    rev = GRID["buyback"] * (sum(m.exp[t] for t in m.T) - m.expoff) + GRID["import_tariff"] * m.expoff \
        + (MILL["fee"] - MILL["var_cost"]) * milled + COLD["fee_per_t"] * sum(m.L[d] for d in m.D)
    cost_imp = GRID["import_tariff"] * sum(m.imp[t] for t in m.T)
    pen = PEN_MULT * WATER3["short_penalty"] * (sum(m.short[d] for d in m.D) + sum(m.unmet[d] for d in m.D) / A10
                                               + sum(m.dry[d] for d in m.D if phase[d] == "field" and not drained[d]))
    for d in m.D:                                           # dry is only possible on field days (pond balance)
        if not (flexible and phase[d] == "field"): m.dry[d].fix(0)
    dem = GRID["demand_charge"] * m.CG if use_imp else 0.0  # LT-B demand charge on the sanctioned load (R2 imports)
    if cold_on: pen = pen + COLD_DEFICIT_USD_PER_KWH * sum(m.hdef[t] for t in m.TC)
    wcost = WATER3["water_cost"] * sum(Q(t) for t in m.TI)
    m.obj = pe.Objective(expr=capex + dem + cost_imp + pen + wcost - rev, sense=pe.minimize)
    m._x = dict(c=c, p0=p0, pr=pr, A10=A10, dd=dd, g=g, tair=tair, rain=rain, etc=etc, sp=sp, phase=phase, flexible=flexible,
                regime=regime, need_fixed=need_fixed, drained=drained, wcost=wcost, capex=capex, rev=rev, cost_imp=cost_imp, pen=pen, dem=dem)
    return m

def solve(m, gap=0.01, tlim=120):
    from pyomo.contrib.appsi.solvers import Highs
    s = Highs(); s.config.mip_gap = gap; s.config.time_limit = tlim; s.config.load_solution = False
    r = s.solve(m)
    ok = r.best_feasible_objective is not None
    if ok: r.solution_loader.load_vars()
    return ok, r


DESIGN = ("Cpv", "Eb", "Pb", "CM", "CC", "CG")

def sub_model(m):
    """Second stage for one year: design values become mutable parameters (m.xp), build costs leave the objective,
    and the objective is operating cost minus revenue for that year. Duals of m.fixx give the cut slopes."""
    x = m._x
    m.obj.deactivate()
    for c in ("cmz", "ccz", "cgz"):
        if hasattr(m, c): getattr(m, c).deactivate()
    for z in (m.zM, m.zC, m.zG): z.fix(0)
    m.xp = pe.Param(list(DESIGN), mutable=True, initialize=0.0)
    m.fixx = pe.Constraint(list(DESIGN), rule=lambda m, k: getattr(m, k) == m.xp[k])
    for k in ("CM", "CC", "CG"): getattr(m, k).setub(None)
    m.oper = pe.Objective(expr=x["dem"] + x["cost_imp"] + x["pen"] + x["wcost"] - x["rev"], sense=pe.minimize)
    return m
