"""Stage 2 run: base pump + PV + battery design for one weather year, plus independent hand checks.
Usage: python3 run_stage2.py [--year YYYY] [--tag NAME]"""
import argparse, json, time
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from params import SITE, PUMP_KW, STAGE1, RES, FIG, RHO_G_KWH, ETA_INV
from base_model import build, solve, extract, pump_coeffs, annual_cost_coeffs
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif"], "font.size": 9, "axes.grid": True, "grid.alpha": .3})

def load_year(year):
    g = pd.read_csv(STAGE1 / "pv_hourly_per_kWp.csv.gz", index_col=0, parse_dates=True)["g_kw_per_kwp"]
    w = pd.read_csv(STAGE1 / "paddy_daily.csv.gz", index_col=0, parse_dates=True)
    if year is None:                                   # median-yield year
        y = g.groupby(g.index.year).sum(); year = int((y - y.median()).abs().idxmin())
    g = g[g.index.year == year]; w = w[w.index.year == year]
    if len(g) == 8784:                                 # leap year: drop 29 Feb to keep 365 days
        g = g[~((g.index.month == 2) & (g.index.day == 29))]; w = w[~((w.index.month == 2) & (w.index.day == 29))]
    vday = (w["irr_keepup"].to_numpy() * SITE["area_ha"] * 10.0 / SITE["eta_app"])   # mm*ha*10 = m3
    return year, g.to_numpy(), vday, w

def hand_min_pv(g, vday, pr):
    """Independent check, no battery: smallest PV (kWp) so that on every day, running the pump whenever PV >= Pmin
    at min(PV, Prated), the water need is met. Bisection on C_PV."""
    c, p0, pmin = pump_coeffs(pr)
    G = g.reshape(-1, 24)
    def ok(C):
        P = np.minimum(C * ETA_INV * G, pr); P = np.where(P >= pmin, P, 0.0)
        Q = np.where(P > 0, c * (P - p0), 0.0).sum(1)
        return np.all(Q >= vday - 1e-6)
    lo, hi = 0.0, 2000.0
    if not ok(hi): return None
    for _ in range(60):
        mid = (lo + hi) / 2; lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    return hi

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--year", type=int); ap.add_argument("--tag", default="run")
    a = ap.parse_args(); RES.mkdir(exist_ok=True); FIG.mkdir(exist_ok=True)
    year, g, vday, w = load_year(a.year)
    rows, best = [], None
    for pr in PUMP_KW:
        c, p0, pmin = pump_coeffs(pr)
        qmax_day = 24 * c * (pr - p0)
        for bat in (True, False):
            r = dict(pump_kw=pr, battery_allowed=bat)
            if qmax_day < vday.max():
                r.update(status="infeasible (pump too small even running 24 h)"); rows.append(r); continue
            if not bat and hand_min_pv(g, vday, pr) is None:
                r.update(status="infeasible without battery (daylight hours too few, hand check)"); rows.append(r); continue
            t0 = time.time(); m = build(g, vday, pr, bat); okk, res = solve(m)
            r.update(status=res.termination_condition.name, solve_s=round(time.time() - t0, 1))
            if okk:
                import pyomo.environ as pe
                r.update(cost_usd_yr=pe.value(m.obj), pv_kwp=pe.value(m.Cpv), bat_kwh=pe.value(m.Eb), bat_kw=pe.value(m.Pb),
                         gap=res.best_objective_bound and abs(res.best_feasible_objective - res.best_objective_bound) / res.best_feasible_objective)
                if best is None or r["cost_usd_yr"] < best[0]["cost_usd_yr"] - 1e-6:
                    best = (r, m)
            rows.append(r)
    tab = pd.DataFrame(rows); tab.to_csv(RES / f"{a.tag}_pump_screen.csv", index=False, float_format="%.3f")
    r, m = best
    op = extract(m, g); op.index = pd.date_range(f"{year}-01-01", periods=len(g), freq="h"); op.index.name = "hour_start_local"
    op.to_csv(RES / f"{a.tag}_hourly_operation.csv.gz", float_format="%.4f")

    # --- checks
    c, p0, pmin = pump_coeffs(r["pump_kw"])
    dq = op.q_m3h.resample("D").sum().to_numpy()
    water_short = float(np.max(vday - dq))                                   # <= 0 means every day met
    bal = float(np.max(np.abs(op.pv_avail_kw + op.dis_kw - op.pump_kw - op.ch_kw - op.curt_kw)))
    hyd_kwh = RHO_G_KWH * SITE["head_m"] * vday.sum()
    pump_kwh = op.pump_kw.sum()
    nb = tab[(tab.pump_kw == r["pump_kw"]) & (~tab.battery_allowed)]
    hand = hand_min_pv(g, vday, r["pump_kw"])
    # energy lower bound on PV: peak-day pump energy at rated efficiency / that day's PV yield
    G = g.reshape(-1, 24).sum(1); need_kwh = RHO_G_KWH * SITE["head_m"] * vday / 0.55
    lb = float(np.max(np.where(vday > 0, need_kwh / (ETA_INV * G), 0)))
    peak_day = int(np.argmax(np.where(vday > 0, need_kwh / (ETA_INV * G), 0)))
    surplus = op.curt_kw.groupby(op.index.month).sum()
    used = op.pump_kw.groupby(op.index.month).sum()
    checks = dict(max_daily_water_shortfall_m3=water_short, max_power_balance_error_kw=bal,
                  wire_to_water_eff_annual=hyd_kwh / pump_kwh,
                  pv_kwp_milp_no_battery=float(nb.pv_kwp.iloc[0]) if len(nb) and "pv_kwp" in nb else None,
                  pv_kwp_hand_bisection_no_battery=hand,
                  pv_kwp_energy_lower_bound=lb, binding_day=str(op.index[peak_day * 24].date()))
    out = dict(year=year, site=SITE, best=r, checks=checks,
               water_need_m3=float(vday.sum()), peak_day_need_m3=float(vday.max()),
               pv_avail_kwh=float(op.pv_avail_kw.sum()), pump_kwh=float(pump_kwh), curtailed_kwh=float(op.curt_kw.sum()),
               curtailed_share_pct=100 * float(op.curt_kw.sum() / op.pv_avail_kw.sum()),
               pump_hours=int(op.pump_on.sum()),
               monthly_used_kwh=used.round(0).to_dict(), monthly_surplus_kwh=surplus.round(0).to_dict(),
               cost_coeffs_usd_per_unit_yr=annual_cost_coeffs(r["pump_kw"]))
    json.dump(out, open(RES / f"{a.tag}_summary.json", "w"), indent=1, default=float)

    # --- figures
    M = list("JFMAMJJASOND")
    fig, ax = plt.subplots(figsize=(6.5, 2.8))
    ax.bar(range(1, 13), used.values, color="0.3", label="Used by pump"); ax.bar(range(1, 13), surplus.values, bottom=used.values, color="0.75", label="Spare (curtailed)")
    ax.set_xticks(range(1, 13), M); ax.set_ylabel("kWh per month"); ax.legend(fontsize=7); ax.set_title(f"PV energy use, base design, year {year}")
    fig.tight_layout(); fig.savefig(FIG / f"{a.tag}_fig1_monthly_energy.png", dpi=300); plt.close(fig)
    d0 = op.index[peak_day * 24]; wk = op.loc[d0 - pd.Timedelta(days=3): d0 + pd.Timedelta(days=4)]
    fig, ax = plt.subplots(figsize=(6.5, 2.8))
    ax.plot(wk.index, wk.pv_avail_kw, "k:", label="PV available"); ax.plot(wk.index, wk.pump_kw, "k-", label="Pump power")
    if wk.soc_kwh.max() > 1e-3: ax.plot(wk.index, wk.soc_kwh, "k--", label="Battery energy (kWh)")
    ax.set_ylabel("kW"); ax.legend(fontsize=7); ax.set_title("Dispatch around the binding (peak-need) day"); fig.autofmt_xdate()
    fig.tight_layout(); fig.savefig(FIG / f"{a.tag}_fig2_peak_week.png", dpi=300); plt.close(fig)
    print(tab.to_string()); print(json.dumps(checks, indent=1, default=float))
    print(json.dumps({k: out[k] for k in ["year", "best", "water_need_m3", "peak_day_need_m3", "curtailed_share_pct", "pump_hours"]}, indent=1, default=float))

if __name__ == "__main__":
    main()
