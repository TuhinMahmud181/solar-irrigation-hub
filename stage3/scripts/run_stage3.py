"""Stage 3 run: superstructure cases on one weather year with balance checks.
Usage: python3 run_stage3.py [--year YYYY] [--tag NAME] [--cases F0-R0,F1-R0,...]"""
import argparse, json, time
import numpy as np, pandas as pd, pyomo.environ as pe
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from params3 import STAGE1, RES, FIG, PUMP_KW, ETA_INV, BAT, WATER3, GRID, MILL, COLD
from model3 import build, solve
from base_model import pump_coeffs
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif"], "font.size": 9, "axes.grid": True, "grid.alpha": .3})
CASES = {"F0-R0": dict(flexible=False, processes=False, regime="R0"),   # = stage 2 problem
         "F1-R0": dict(flexible=True, processes=False, regime="R0"),
         "P-R0": dict(flexible=True, processes=True, regime="R0"),
         "P-R1": dict(flexible=True, processes=True, regime="R1"),
         "P-R2": dict(flexible=True, processes=True, regime="R2"),
         "P-R1-forced": dict(flexible=True, processes=True, regime="R1", force=True)}   # mill and 100 t cold room forced in
# With grid export the MILP closes its gap slowly (49% after 150 s in the first try). For these cases the pump on/off
# schedule is fixed at the P-R0 optimum and the rest is solved as an LP (a feasible design: an upper bound), and the
# LP relaxation gives a lower bound. Both are reported.
FIXU = {"P-R1", "P-R2", "P-R1-forced"}

def load_year(year):
    h = pd.read_csv(STAGE1 / "pv_hourly_per_kWp.csv.gz", index_col=0, parse_dates=True)[["g_kw_per_kwp", "t_air"]]
    w = pd.read_csv(STAGE1 / "paddy_daily.csv.gz", index_col=0, parse_dates=True)
    if year is None:
        y = h.g_kw_per_kwp.groupby(h.index.year).sum(); year = int((y - y.median()).abs().idxmin())
    h = h[h.index.year == year]; w = w[w.index.year == year]
    h = h[~((h.index.month == 2) & (h.index.day == 29))]; w = w[~((w.index.month == 2) & (w.index.day == 29))]
    return year, h, w

V = lambda x: float(pe.value(x, exception=False) or 0.0)
def arr(var, T, keys=None):
    a = np.zeros(T)
    for k in (keys if keys is not None else var):
        a[k] = V(var[k])
    return a

def results(m):
    x = m._x; T = len(x["g"]); D = T // 24
    o = dict(pv_kw=V(m.Cpv) * ETA_INV * x["g"], dis=arr(m.dis, T), ch=arr(m.ch, T), curt=arr(m.curt, T), exp=arr(m.exp, T),
             imp=arr(m.imp, T), soc=arr(m.soc, T), pump=arr(m.Pp, T, m.TI), u=arr(m.u, T, m.TI),
             mill_t=arr(m.M, T, m.TM), stock=arr(m.S, T), cold=arr(m.Pc, T, m.TC), E=arr(m.E, T, m.TC))
    o["mill"] = MILL["e_kwh_per_t"] * o["mill_t"]
    o["q"] = np.where(o["u"] > 0.5, x["c"] * (o["pump"] - x["p0"]), 0.0)
    daily = dict(acc=np.array([V(m.acc[d]) for d in m.D]), W=np.array([V(m.W[d]) for d in m.D]), L=np.array([V(m.L[d]) for d in m.D]),
                 h=np.array([V(m.h[d]) if m.h[d].value is not None else np.nan for d in m.D]),
                 spill=np.array([V(m.spill[d]) for d in m.D]), short=np.array([V(m.short[d]) for d in m.D]))
    return o, daily

def checks(m, o, dl):
    x = m._x; T = len(o["pv_kw"]); A10 = x["A10"]; ck = {}
    ck["power_balance_max_err_kw"] = float(np.max(np.abs(o["pv_kw"] + o["dis"] + o["imp"] - o["pump"] - o["ch"] - o["curt"] - o["exp"] - o["mill"] - o["cold"])))
    soc_next = np.roll(o["soc"], -1)
    ck["soc_closure_max_err_kwh"] = float(np.max(np.abs(soc_next - o["soc"] - BAT["eta_ch"] * o["ch"] + o["dis"] / BAT["eta_dis"])))
    ck["soc_le_capacity"] = bool(np.all(o["soc"] <= V(m.Eb) + 1e-6))
    ck["simultaneous_charge_discharge_kwh"] = float(np.sum(np.minimum(o["ch"], o["dis"])))
    ck["binary_ok_pump_within_bounds"] = bool(np.all(o["pump"] <= x["pr"] * o["u"] + 1e-6))
    # water
    qd = o["q"].reshape(-1, 24).sum(1); phase = x["phase"]
    if x["flexible"]:
        f = np.where(phase == "field")[0]; err = 0.0; hprev = None
        for i, d in enumerate(f):
            new = i == 0 or f[i - 1] != d - 1
            hp = WATER3["h_start"] if new else dl["h"][d - 1]
            err = max(err, abs(dl["h"][d] - (hp + qd[d] / A10 + x["rain"][d] - x["etc"][d] - x["sp"][d] - dl["spill"][d])))
        ck["ponding_recursion_max_err_mm"] = err
        ck["max_pond_mm"] = float(np.nanmax(dl["h"][f])); fd = f[~x["drained"][f]]; ck["min_pond_mm_before_drainage"] = float(np.min(dl["h"][fd]))
        ck["total_shortfall_mm"] = float(dl["short"].sum())
        ck["field_season_pumped_m3"] = float(qd[f].sum())
    need = x["need_fixed"]; dd = np.where((not x["flexible"]) | (phase == "prep"), need, 0)
    ck["fixed_need_days_max_shortfall_m3"] = float(np.max(dd - qd))
    ck["annual_pumped_m3"] = float(qd.sum())
    # paddy (mill)
    ck["paddy_accepted_t"] = float(dl["acc"].sum()); ck["paddy_milled_t"] = float(o["mill_t"].sum())
    ck["paddy_mass_balance_err_t"] = abs(ck["paddy_accepted_t"] - ck["paddy_milled_t"])
    ck["paddy_offer_t"] = float(x["dd"]["offer"].sum())
    # cold room energy balance: sum(COP*P) = losses + respiration + field heat + (E_end - E_start)
    tc = sorted(m.TC)
    if tc and V(m.CC) > 1e-6:
        cop = x["dd"]["cop"]; CC = V(m.CC); t_ = np.array(tc[:-1])
        cool = np.sum(cop[t_] * o["cold"][t_])
        loss = np.sum(COLD["ua"] * CC * (x["tair"][t_] - COLD["T_max"]) + COLD["ua"] / COLD["c_th"] * o["E"][t_]
                      + COLD["q_resp"] * dl["W"][t_ // 24] + COLD["field_heat"] * dl["L"][t_ // 24] / 24)
        ck["cold_energy_balance_err_kwh"] = float(abs(cool - loss - (o["E"][tc[-1]] - o["E"][tc[0]])))
        Troom = COLD["T_max"] - o["E"][tc] / (COLD["c_th"] * CC)
        ck["cold_T_room_min_C"] = float(Troom.min()); ck["cold_T_room_max_C"] = float(Troom.max())
        ck["cold_loaded_t"] = float(dl["L"].sum()); ck["cold_peak_stock_t"] = float(dl["W"].max())
        ck["cold_kwh_e"] = float(o["cold"].sum()); ck["cold_kwh_e_per_t"] = ck["cold_kwh_e"] / max(ck["cold_loaded_t"], 1e-9)
    # money: recompute objective from flows
    milled = o["mill_t"].sum(); expo = o["exp"].sum(); impo = o["imp"].sum(); off = V(m.expoff)
    rev = GRID["buyback"] * (expo - off) + GRID["import_tariff"] * off + (MILL["fee"] - MILL["var_cost"]) * milled + COLD["fee_per_t"] * dl["L"].sum()
    ck["revenue_recomputed_usd"] = float(rev); ck["revenue_model_usd"] = V(x["rev"])
    ck["objective_recomputed_err_usd"] = abs(V(x["capex"]) + GRID["import_tariff"] * impo + WATER3["short_penalty"] * dl["short"].sum()
                                            + WATER3["water_cost"] * o["q"].sum() - rev - V(m.obj))
    ck["water_need_keepup_m3"] = float(need.sum())
    ck["energy_mwh"] = {k: float(o[k].sum() / 1000) for k in ("pv_kw", "pump", "mill", "cold", "exp", "imp", "curt")}
    ck["energy_mwh"]["battery_loss"] = float((o["ch"].sum() - o["dis"].sum()) / 1000)
    ck["net_offset_le_import"] = bool(off <= impo + 1e-6)
    return ck

def summarize(m, res):
    x = m._x
    return dict(pump_kw=x["pr"], status=res.termination_condition.name, cost_usd_yr=V(m.obj),
                gap=abs(res.best_feasible_objective - res.best_objective_bound) / abs(res.best_feasible_objective) if res.best_objective_bound is not None else None,
                pv_kwp=V(m.Cpv), bat_kwh=V(m.Eb), bat_kw=V(m.Pb), grid_kw=V(m.CG), mill_tph=V(m.CM), cold_t=V(m.CC),
                capex_ann_usd=V(x["capex"]), revenue_usd=V(x["rev"]), import_cost_usd=V(x["cost_imp"]), penalty_usd=V(x["pen"]), water_cost_usd=V(x["wcost"]),
                z_grid=round(V(m.zG)), z_mill=round(V(m.zM)), z_cold=round(V(m.zC)))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--year", type=int); ap.add_argument("--tag", default="run")
    ap.add_argument("--cases", default=",".join(CASES)); ap.add_argument("--tlim", type=float, default=120)
    ap.add_argument("--pumps", default="30,37"); ap.add_argument("--screen", action="store_true",
                    help="LP-relaxation screen over all pumps that can meet the peak day (slow on 8,760 h)")
    a = ap.parse_args(); RES.mkdir(exist_ok=True); FIG.mkdir(exist_ok=True)
    year, h, w = load_year(a.year)
    vmax = (w["irr_keepup"].to_numpy() * 10 * 10 / 0.8).max()
    cand = [p for p in PUMP_KW if 24 * pump_coeffs(p)[0] * (p - pump_coeffs(p)[1]) >= vmax]
    if a.pumps and not a.screen: cand = [float(p) for p in a.pumps.split(",")]
    rows, best, allck, useq = [], {}, {}, {}
    for name in a.cases.split(","):
        kw = CASES[name]
        # LP-relaxation screen over pumps, then MILP for the two best
        if a.screen:
            lp = []
            for pr in cand:
                t0 = time.time(); m = build(h, w, pr, relax=True, **kw); ok, r = solve(m, tlim=a.tlim)
                if ok: lp.append((V(m.obj), pr)); print(f"{name} LP pump {pr}: {V(m.obj):.0f} ({time.time()-t0:.0f}s)", flush=True)
            lp = sorted(lp)[:2]
        else:
            lp = [(None, pr) for pr in cand]
        for lb, pr in lp:
            t0 = time.time()
            if name in FIXU and pr in useq:
                mr = build(h, w, pr, relax=True, **kw); okr, rr = solve(mr, tlim=a.tlim); lb = V(mr.obj) if okr else None
                m = build(h, w, pr, **kw)
                for t in m.TI: m.u[t].fix(useq[pr].get(t, 0))
                ok, r = solve(m, tlim=a.tlim)
            else:
                m = build(h, w, pr, **kw); ok, r = solve(m, tlim=a.tlim)
            row = dict(case=name, lp_bound=lb, solve_s=round(time.time() - t0, 1),
                       method="pump schedule fixed at P-R0, LP" if (name in FIXU and pr in useq) else "MILP")
            if ok and name == "P-R0": useq[pr] = {t: round(V(m.u[t])) for t in m.TI}
            if ok:
                row.update(summarize(m, r)); print(name, row, flush=True)
                if name not in best or row["cost_usd_yr"] < best[name][0]["cost_usd_yr"]:
                    o, dl = results(m); best[name] = (row, m, o, dl)
            else: row.update(pump_kw=pr, status=r.termination_condition.name)
            rows.append(row)
    tab = pd.DataFrame(rows); tab.to_csv(RES / f"{a.tag}_cases.csv", index=False, float_format="%.3f")
    for name, (row, m, o, dl) in best.items():
        allck[name] = checks(m, o, dl)
        idx = pd.date_range(f"{year}-01-01", periods=len(o["pv_kw"]), freq="h")
        pd.DataFrame({k: v for k, v in o.items()}, index=idx).to_csv(RES / f"{a.tag}_{name}_hourly.csv.gz", float_format="%.4f")
        pd.DataFrame(dl, index=w.index).to_csv(RES / f"{a.tag}_{name}_daily.csv", float_format="%.4f")
    summ = dict(year=year, cases={k: v[0] for k, v in best.items()}, checks=allck,
                stage2_reference_note="F0-R0 is the stage 2 problem; compare with stage 2 summary cost.")
    json.dump(summ, open(RES / f"{a.tag}_summary.json", "w"), indent=1, default=float)
    figures(best, a.tag, year)

def figures(best, tag, year):
    key = "P-R1" if "P-R1" in best else list(best)[-1]
    _, m, o, dl = best[key]; idx = pd.date_range(f"{year}-01-01", periods=len(o["pv_kw"]), freq="h")
    df = pd.DataFrame({"Pump": o["pump"], "Mill": o["mill"], "Cold room": o["cold"], "Export": o["exp"],
                       "Battery loss": o["ch"] - o["dis"], "Curtailed": o["curt"]}, index=idx)
    mon = df.resample("MS").sum() / 1000
    fig, ax = plt.subplots(figsize=(6.3, 3))
    mon.index = mon.index.strftime("%b"); mon.plot.bar(stacked=True, ax=ax, width=.8, colormap="tab10")
    ax.set_ylabel("MWh per month"); ax.set_xlabel(""); ax.set_title(f"Where the PV energy goes, case {key} (synthetic weather)")
    ax.legend(fontsize=7, ncol=3); fig.tight_layout(); fig.savefig(FIG / f"{tag}_fig1_monthly_energy.png", dpi=200); plt.close(fig)
    names = list(best); cost = [best[n][0]["cost_usd_yr"] for n in names]
    fig, ax = plt.subplots(figsize=(6.3, 2.6)); ax.bar(names, cost, color="0.4")
    for i, c in enumerate(cost): ax.text(i, c, f"{c:,.0f}", ha="center", va="bottom", fontsize=7)
    ax.set_ylabel("Net annual cost, USD/yr"); ax.set_title("Net annual cost by case (placeholder costs, synthetic weather)")
    fig.tight_layout(); fig.savefig(FIG / f"{tag}_fig2_case_costs.png", dpi=200); plt.close(fig)
    if "F1-R0" in best and "F0-R0" in best:
        fig, ax = plt.subplots(figsize=(6.3, 2.6))
        for n in ("F0-R0", "F1-R0"):
            q = pd.Series(best[n][2]["q"], index=idx).resample("D").sum(); ax.plot(q.index, q, lw=.8, label=n)
        ax.set_ylabel("Water pumped, m³/day"); ax.legend(fontsize=7); ax.set_title("Daily pumping: fixed daily need (F0) vs flexible ponding (F1)")
        fig.tight_layout(); fig.savefig(FIG / f"{tag}_fig3_daily_pumping.png", dpi=200); plt.close(fig)

if __name__ == "__main__":
    main()
