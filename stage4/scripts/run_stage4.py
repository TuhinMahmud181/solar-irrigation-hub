"""Stage 4: two-stage stochastic design over the 25 real weather years 2001-2025.
Usage: python3 run_stage4.py --pump 30 --regime R0 [--extras]
Each weather year is one equally likely scenario. First stage: PV, battery, mill, cold room, grid link (pump fixed
per run). Second stage: the full 8,760-h operation of that year (stage 3 model, pump on/off relaxed in the
decomposition and checked with on/off afterwards).
Outputs results/{tag}_summary.json and results/{tag}_years_{design}.csv with tag = p{pump}_{regime}."""
import argparse, json, time, itertools
import numpy as np, pandas as pd
from common4 import YEARS, RES, year_data, capex_value, STAGE1
from bend4 import Pool, benders
from model4 import DESIGN

def stage3_design(regime):
    s = json.load(open(STAGE1.parents[2] / "stage3" / "results" / "real_summary.json"))
    c = s["cases"][{"R0": "P-R0", "R1": "P-R1", "R2": "P-R2"}[regime]]
    return dict(Cpv=c["pv_kwp"], Eb=c["bat_kwh"], Pb=c["bat_kw"], CM=c["mill_tph"], CC=c["cold_t"], CG=c["grid_kw"])

def year_features():
    rows = []
    for y in YEARS:
        h, w = year_data(y); g = h.g_kw_per_kwp; d = g.groupby(g.index.normalize()).sum()   # not resample: it would put the removed 29 Feb back as a zero-sun day
        jf = d[(d.index.month <= 2)]
        rows.append(dict(year=y, pv_annual=g.sum(), pv_janfeb=jf.sum(), pv_janfeb_min3d=jf.rolling(3).sum().min(),
                         need_boro=w.irr_keepup[w.season == "boro"].sum(), need_aman=w.irr_keepup[w.season == "aman"].sum(),
                         rain=w.rain.sum()))
    return pd.DataFrame(rows).set_index("year")

def kmedoids(F, k):
    Z = ((F - F.mean()) / F.std()).to_numpy(); D = np.linalg.norm(Z[:, None] - Z[None], axis=2)
    best = None
    for c in itertools.combinations(range(len(F)), k):
        cost = D[:, c].min(1).sum()
        if best is None or cost < best[0]: best = (cost, c)
    lab = D[:, best[1]].argmin(1)
    return [int(F.index[i]) for i in best[1]], [float((lab == j).mean()) for j in range(k)]

def evaluate(pool, pr, x, z, keys, cmd="detail"):
    out = pool.run(x, cmd, only=keys); cap = capex_value(pr, x, z)
    rows = []
    for k in keys:
        o = out[k]; r = dict(year=k, capex_ann_usd=cap, oper_usd=o["Q"], total_usd=cap + o["Q"], status=o["status"], solve_s=o["t"])
        if "bound" in o: r["oper_bound_usd"] = o["bound"]
        r.update(o.get("det", {})); rows.append(r)
    return pd.DataFrame(rows)

def zof(x): return dict(zM=int(x["CM"] > 1e-6), zC=int(x["CC"] > 1e-6), zG=int(x["CG"] > 1e-6))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--pump", type=float, default=30.0); ap.add_argument("--regime", default="R0")
    ap.add_argument("--extras", action="store_true", help="out-of-sample split, k-medoids reduction, on/off pump check")
    ap.add_argument("--nw", type=int, default=4)
    a = ap.parse_args(); import model4
    tag = f"p{int(a.pump)}_{a.regime}" + (f"_pen{model4.PEN_MULT:g}" if model4.PEN_MULT != 1 else "") + ("_nocold" if __import__("os").environ.get("NO_COLD") else ""); RES.mkdir(exist_ok=True)
    logf = open(RES / f"{tag}_log.txt", "w")
    def log(s): print(s, flush=True); logf.write(s + "\n"); logf.flush()
    T0 = time.time(); S = dict(pump_kw=a.pump, regime=a.regime, years=YEARS, penalty_mult=model4.PEN_MULT, cold_room_offered=not bool(__import__("os").environ.get("NO_COLD")))
    ev_keys = ["EV"] + (["EV:2001-2015"] if a.extras else [])
    pool = Pool(YEARS + ev_keys, a.pump, a.regime, nw=a.nw); log(f"pool ready {time.time()-T0:.0f}s")
    x3 = stage3_design(a.regime); S["stage3_design_2014_milp"] = x3
    ev = benders(a.pump, a.regime, [["EV"]], [x3], pool, log=log, tag="EV")[0]
    log(f"EV design {ev['x']} {ev['z']} cost {ev['cost']:.1f} ({time.time()-T0:.0f}s)")
    rp = benders(a.pump, a.regime, [YEARS], [x3, ev["x"]], pool, log=log, tag="RP")[0]
    log(f"RP design {rp['x']} {rp['z']} cost {rp['cost']:.1f} gap {rp['gap']:.4%} ({time.time()-T0:.0f}s)")
    ws = benders(a.pump, a.regime, [[y] for y in YEARS], [x3, rp["x"]], pool, log=log, tag="WS")
    log(f"WS done ({time.time()-T0:.0f}s)")
    wsd = pd.DataFrame([dict(year=r["keys"][0], cost=r["cost"], gap=r["gap"], **r["x"], **r["z"]) for r in ws]).set_index("year")
    wsd.to_csv(RES / f"{tag}_wait_and_see.csv", float_format="%.4f")
    med_year = 2014; worst_year = int(wsd.cost.idxmax())
    designs = {"RP": (rp["x"], rp["z"]), "EV": (ev["x"], ev["z"]),
               "MED": (wsd.loc[med_year, list(DESIGN)].to_dict(), wsd.loc[med_year, ["zM", "zC", "zG"]].astype(int).to_dict()),
               "WORST": (wsd.loc[worst_year, list(DESIGN)].to_dict(), wsd.loc[worst_year, ["zM", "zC", "zG"]].astype(int).to_dict())}
    ev_tab = {}
    for n, (x, z) in designs.items():
        t = evaluate(pool, a.pump, x, z, YEARS); t.to_csv(RES / f"{tag}_years_{n}.csv", index=False, float_format="%.4f")
        ev_tab[n] = dict(design=x, z=z, expected_cost=float(t.total_usd.mean()), worst_year_cost=float(t.total_usd.max()),
                         capex_ann=float(t.capex_ann_usd.iloc[0]), mean_unmet_prep_m3=float(t.unmet_prep_m3.mean()),
                         mean_short_mm=float(t.short_mm.mean()), years_with_shortfall=int(((t.unmet_prep_m3 > 1) | (t.short_mm > 0.01) | (t.dry_pen_mm > 0.01)).sum()),
                         mean_penalty=float(t.penalty_usd.mean()), mean_export_mwh=float(t.export_mwh.mean()),
                         mean_curt_mwh=float(t.curt_mwh.mean()), mean_cold_deficit_kwh=float(t.cold_deficit_kwh.mean()))
        log(f"eval {n}: E[cost] {ev_tab[n]['expected_cost']:.1f}, shortfall years {ev_tab[n]['years_with_shortfall']} ({time.time()-T0:.0f}s)")
    RP = ev_tab["RP"]["expected_cost"]; WS = float(wsd.cost.mean())
    S.update(EV_problem=dict(cost=ev["cost"], x=ev["x"], z=ev["z"], iters=ev["iters"], gap=ev["gap"]),
             RP_problem=dict(cost=rp["cost"], lb=rp["lb"], gap=rp["gap"], iters=rp["iters"], x=rp["x"], z=rp["z"]),
             WS=WS, EEV=ev_tab["EV"]["expected_cost"], VSS=ev_tab["EV"]["expected_cost"] - RP, EVPI=RP - WS,
             cost_of_median_year_design=ev_tab["MED"]["expected_cost"] - RP, cost_of_worst_year_design=ev_tab["WORST"]["expected_cost"] - RP,
             median_year=med_year, worst_year=worst_year, designs=ev_tab,
             RP_converged=rp["converged"], convergence_RP=rp["hist"], convergence_EV=ev["hist"], ws_iters=[r["iters"] for r in ws])
    log(f"RP {RP:.1f} EEV {S['EEV']:.1f} VSS {S['VSS']:.1f} WS {WS:.1f} EVPI {S['EVPI']:.1f}")
    json.dump(S, open(RES / f"{tag}_summary.json", "w"), indent=1, default=float)
    if a.extras:
        tr, te = [y for y in YEARS if y <= 2015], [y for y in YEARS if y > 2015]
        rp_tr = benders(a.pump, a.regime, [tr], [x3, rp["x"]], pool, log=log, tag="RP-train")[0]
        ev_tr = benders(a.pump, a.regime, [["EV:2001-2015"]], [x3, ev["x"]], pool, log=log, tag="EV-train")[0]
        oos = {}
        for n, r in (("RP_train", rp_tr), ("EV_train", ev_tr)):
            t = evaluate(pool, a.pump, r["x"], r["z"], te); t.to_csv(RES / f"{tag}_oos_{n}.csv", index=False, float_format="%.4f")
            oos[n] = dict(design=r["x"], z=r["z"], in_sample_cost=r["cost"], test_expected_cost=float(t.total_usd.mean()),
                          test_years_with_shortfall=int(((t.unmet_prep_m3 > 1) | (t.short_mm > 0.01) | (t.dry_pen_mm > 0.01)).sum()))
        t = evaluate(pool, a.pump, rp["x"], rp["z"], te); oos["RP_all_on_test"] = float(t.total_usd.mean())
        S["out_of_sample"] = dict(train=tr, test=te, **oos); log(f"OOS {json.dumps(oos, default=float)}")
        F = year_features(); F.to_csv(RES / "year_features.csv", float_format="%.3f")
        red = {}
        for k in (3, 5, 8):
            med, wt = kmedoids(F, k)
            r = benders(a.pump, a.regime, [med], [x3, rp["x"]], pool, log=log, tag=f"KM{k}", wts=[wt])[0]
            t = evaluate(pool, a.pump, r["x"], r["z"], YEARS, cmd="eval")
            red[k] = dict(medoids=med, weights=wt, design=r["x"], z=r["z"], reduced_cost=r["cost"], cost_on_25_years=float(t.total_usd.mean()))
            log(f"k-medoids {k}: {med} PV {r['x']['Cpv']:.1f} cost on 25 yrs {red[k]['cost_on_25_years']:.1f}")
        S["kmedoids"] = red
        json.dump(S, open(RES / f"{tag}_summary.json", "w"), indent=1, default=float)
    pool.close()
    if a.extras and not __import__("os").environ.get("SKIP_ONOFF"):   # on/off pump check of the stochastic design (MILP per year, design fixed)
        pm = Pool(YEARS, a.pump, a.regime, relax_u=False, nw=a.nw, tlim=120)
        t = evaluate(pm, a.pump, rp["x"], rp["z"], YEARS); t.to_csv(RES / f"{tag}_years_RP_onoff.csv", index=False, float_format="%.4f")
        S["onoff_check_RP"] = dict(expected_cost=float(t.total_usd.mean()), relaxed_expected_cost=RP,
                                   years_with_shortfall=int(((t.unmet_prep_m3 > 1) | (t.short_mm > 0.01) | (t.dry_pen_mm > 0.01)).sum()),
                                   mean_unmet_prep_m3=float(t.unmet_prep_m3.mean()), mean_short_mm=float(t.short_mm.mean()),
                                   statuses=t.status.value_counts().to_dict())
        log(f"on/off check: {S['onoff_check_RP']}"); pm.close()
        json.dump(S, open(RES / f"{tag}_summary.json", "w"), indent=1, default=float)
    log(f"done {time.time()-T0:.0f}s")

if __name__ == "__main__":
    main()
