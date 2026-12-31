"""Fig. 7: paid export (R1), expected cost and PV capacity across buyback tariff (rows; NESCO 8.3225 BDT/kWh is the base, 7.25 the BREB alternative) and export limit. Colour-blind-safe palette."""
import json, importlib.util
from pathlib import Path
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[2]; OUT = ROOT / "stage6" / "figures"
def load(stage):
    sp = importlib.util.spec_from_file_location(f"c_{stage}", ROOT / stage / "scripts" / "common4.py"); m = importlib.util.module_from_spec(sp)
    import sys; sys.path.insert(0, str(ROOT / stage / "scripts")); sp.loader.exec_module(m); sys.path.pop(0); return m
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif"], "font.size": 9})
OI = {"orange": "#E69F00", "sky": "#56B4E9", "green": "#009E73", "blue": "#0072B2", "verm": "#D55E00", "purple": "#CC79A7"}

# Fig 7
RES5 = load("stage5").RES
L = lambda t: json.load(open(RES5 / f"{t}.json")) if (RES5 / f"{t}.json").exists() else None
BM, CAPS = [0.52, 0.72, 0.864124, 0.991955, 1.5], [25, 50, 100]
def r1(b, c): return L(f"R1_b0.864_c{c}") if abs(b - 0.864124) < 1e-6 else L(f"R1_b0.992_c{c}") if abs(b - 0.991955) < 1e-6 else L(f"R1_b{b:g}_c{c}")
cost = np.full((len(BM), len(CAPS)), np.nan); pv = cost.copy()
for i, b in enumerate(BM):
    best = None
    for j, c in enumerate(CAPS):
        s = r1(b, c)
        if s is None: continue
        if best is not None and best["expected_cost"] < s["expected_cost"]: s = best
        best = s; cost[i, j] = s["expected_cost"] / 1000; pv[i, j] = s["design"]["Cpv"]
fig, ax = plt.subplots(1, 2, figsize=(6.8, 3.3))
for a, Z, t, fmt, cm in ((ax[0], cost, "Expected cost, thousand USD/yr", "{:.1f}", "YlOrRd"), (ax[1], pv, "PV built, kWp", "{:.0f}", "YlGnBu")):
    norm = matplotlib.colors.Normalize(np.nanmin(Z), np.nanmax(Z)); cmap = plt.get_cmap(cm)
    a.imshow(Z, cmap=cmap, norm=norm, aspect="auto", origin="lower")
    a.set_xticks(range(len(CAPS)), [f"{c}" for c in CAPS]); a.set_yticks(range(len(BM)), [("7.25 (BREB)" if abs(b - 0.864124) < 1e-6 else "8.32 (base)" if abs(b - 0.991955) < 1e-6 else f"{8.39*b:.2f}") for b in BM])
    a.set_xlabel("Export limit, kW"); a.set_ylabel("Buyback, BDT/kWh"); a.set_title(t, fontsize=10); a.tick_params(labelsize=9.5); a.xaxis.label.set_size(10); a.yaxis.label.set_size(10)
    for i in range(len(BM)):
        for j in range(len(CAPS)):
            if np.isnan(Z[i, j]): continue
            r, g, bb, _ = cmap(norm(Z[i, j])); lum = .299 * r + .587 * g + .114 * bb
            a.text(j, i, fmt.format(Z[i, j]), ha="center", va="center", fontsize=9.5, fontweight="bold", color="black" if lum > .5 else "white")
fig.tight_layout(); fig.savefig(OUT / "fig7_policy_map.png", dpi=300); plt.close(fig)
print("ok")
