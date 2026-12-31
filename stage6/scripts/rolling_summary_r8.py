"""Summary of the rolling-horizon runs: end-value variants (stage6/rolling/r8) and the earlier runs (stage6/rolling)."""
import json, glob
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; R = ROOT / "stage6" / "rolling"
out = {}
def summ(tag, files):
    d = [json.load(open(f)) for f in sorted(files)]
    cap = float(pd.read_csv(ROOT / "stage4" / "results_v2" / f"{tag}_years_RP.csv")["capex_ann_usd"].iloc[0])
    pf = np.array([x["perfect_foresight"]["oper"] for x in d]); rh = np.array([x["rolling"]["oper_adj"] for x in d])
    g = lambda k, w: np.array([x[w][k] for x in d])
    short = lambda w: (g("unmet_prep_m3", w) > 1) | (g("short_mm", w) > 0.01) | (np.array([x[w].get("dry_pen_mm", 0.0) for x in d]) > 0.01)   # dry_pen_mm: runs from 22 Dec 2026 on
    return dict(n=len(d), E_pf=cap + pf.mean(), E_rh=cap + rh.mean(), gap=rh.mean() - pf.mean(), gap_max=float((rh - pf).max()),
                gap_max_year=int(d[int(np.argmax(rh - pf))]["year"]), unmet_pf=g("unmet_prep_m3", "perfect_foresight").mean(),
                unmet_rh=g("unmet_prep_m3", "rolling").mean(), yrs_pf=int(short("perfect_foresight").sum()), yrs_rh=int(short("rolling").sum()),
                pen_pf=g("penalty_usd", "perfect_foresight").mean(), pen_rh=g("penalty_usd", "rolling").mean(),
                exp_pf=g("export_mwh", "perfect_foresight").mean(), exp_rh=g("export_mwh", "rolling").mean(),
                pumped_pf=g("pumped_m3", "perfect_foresight").mean(), pumped_rh=g("pumped_m3", "rolling").mean(),
                per_year={int(x["year"]): float(r - p) for x, r, p in zip(d, rh, pf)})
for tag in ("p30_R0", "p30_R1_b832"):
    for wd in (2, 3):
        out[f"{tag}_w{wd}_none_s0.95"] = summ(tag, glob.glob(str(R / f"{tag}_*_w{wd}.json")))
        out[f"{tag}_w{wd}_dual_s0.95"] = summ(tag, glob.glob(str(R / "r8" / f"{tag}_*_w{wd}_dual_s0.95.json")))
    for v in ("dual_s0.8", "dual_s1", "floor_s0.95"):
        fs = glob.glob(str(R / "r8" / f"{tag}_*_w2_{v}.json"))
        if fs: out[f"{tag}_w2_{v}"] = summ(tag, fs)
    out[f"{tag}_w14_dual_s0.95"] = summ(tag, glob.glob(str(R / "r8" / f"{tag}_*_w14_dual_s0.95.json")))
for k, o in out.items():
    print(f"{k:28s} n{o['n']:2d} E {o['E_pf']:.0f}->{o['E_rh']:.0f} gap {o['gap']:.0f} max {o['gap_max']:.0f}({o['gap_max_year']}) unmet {o['unmet_pf']:.0f}->{o['unmet_rh']:.0f} yrs {o['yrs_pf']}->{o['yrs_rh']} pen {o['pen_pf']:.0f}->{o['pen_rh']:.0f} exp {o['exp_pf']:.1f}->{o['exp_rh']:.1f} pump {o['pumped_pf']/1e3:.1f}->{o['pumped_rh']/1e3:.1f}")
json.dump(out, open(R / "r8" / "summary_r8.json", "w"), indent=1, default=float)
