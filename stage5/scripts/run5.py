"""Stage 5 experiment driver (lean): the stochastic design is solved on the 5 representative weather years of
stage 4 (k-medoids 2006, 2009, 2021, 2022, 2025, weights .12 .40 .12 .12 .24; +0.4% against the full 25-year
problem in stage 4) and then evaluated on all 25 years 2001-2025 with the design fixed.
Usage: [env switches, see env5.py] python3 run5.py --tag NAME --regime R1 [--pump 30] [--full]
--full solves on all 25 years instead (used to spot-check the reduction). Writes results/{tag}.json."""
import argparse, json, time
import pandas as pd
from common4 import YEARS, RES, capex_value
from bend4 import Pool, benders
import env5
from params3 import GRID

MED, WTS = [2006, 2009, 2021, 2022, 2025], [0.12, 0.40, 0.12, 0.12, 0.24]
S4 = RES.parents[1] / "stage4" / RES.name

def start_design(regime, pump):
    for t in (f"p{pump}_{regime}", f"p{pump}_{regime}_nocold"):
        f = S4 / f"{t}_summary.json"
        if f.exists(): return json.load(open(f))["designs"]["RP"]["design"]
    return dict(Cpv=160.0, Eb=100.0, Pb=20.0, CM=0.5556, CC=0.0, CG=0.0 if regime == "R0" else 50.0)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--tag", required=True); ap.add_argument("--regime", default="R0")
    ap.add_argument("--pump", type=int, default=30); ap.add_argument("--full", action="store_true"); ap.add_argument("--nw", type=int, default=4)
    a = ap.parse_args(); T0 = time.time(); RES.mkdir(exist_ok=True)
    keys = YEARS; grp, wts = (YEARS, None) if a.full else (MED, [WTS])
    pool = Pool(keys, a.pump, a.regime, nw=a.nw)
    x0 = start_design(a.regime, a.pump)
    r = benders(a.pump, a.regime, [grp], [x0], pool, tag=a.tag, wts=wts, log=lambda s: None)[0]
    out = pool.run(r["x"], "detail", only=YEARS); pool.close()
    cap = capex_value(a.pump, r["x"], r["z"])
    t = pd.DataFrame([dict(year=k, oper=out[k]["Q"], **out[k].get("det", {})) for k in YEARS]).set_index("year")
    t.to_csv(RES / f"{a.tag}_years.csv", float_format="%.4f")
    S = dict(tag=a.tag, regime=a.regime, pump_kw=a.pump, full=a.full, buyback_usd_kwh=GRID["buyback"], cap_max_kw=GRID["cap_max"],
             flexible=env5.FLEX, cold_force_t=env5.COLD_FORCE, cold_band=env5.COLD_BAND, cg_min=env5.CG_MIN,
             cold_offered=not bool(__import__("os").environ.get("NO_COLD")),
             design=r["x"], z=r["z"], solve_cost=r["cost"], solve_lb=r["lb"], gap=r["gap"], iters=r["iters"], converged=r["converged"],
             capex_ann=cap, expected_cost=cap + float(t.oper.mean()), worst_year_cost=cap + float(t.oper.max()),
             years_with_shortfall=int(((t.unmet_prep_m3 > 1) | (t.short_mm > 0.01) | (t.dry_pen_mm > 0.01)).sum()),
             mean_unmet_m3=float(t.unmet_prep_m3.mean()), mean_short_mm=float(t.short_mm.mean()), mean_penalty=float(t.penalty_usd.mean()),
             export_mwh=float(t.export_mwh.mean()), import_mwh=float(t.import_mwh.mean()), curt_mwh=float(t.curt_mwh.mean()),
             pv_mwh=float(t.pv_mwh.mean()), pumped_m3=float(t.pumped_m3.mean()), milled_t=float(t.milled_t.mean()),
             cold_loaded_t=float(t.cold_loaded_t.mean()), cold_deficit_kwh=float(t.cold_deficit_kwh.mean()),
             revenue=float(t.revenue_usd.mean()), import_cost=float(t.import_cost_usd.mean()), seconds=time.time() - T0)
    json.dump(S, open(RES / f"{a.tag}.json", "w"), indent=1, default=float)
    print(f"{a.tag}: PV {r['x']['Cpv']:.1f} Eb {r['x']['Eb']:.1f} CG {r['x']['CG']:.1f} CC {r['x']['CC']:.1f} z {r['z']} "
          f"E25 {S['expected_cost']:.0f} short {S['years_with_shortfall']} gap {r['gap']:.4%} ({S['seconds']:.0f}s)", flush=True)

if __name__ == "__main__": main()
