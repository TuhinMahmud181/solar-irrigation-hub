"""Stage 5 figures. Usage: python3 figs5.py"""
import json, glob
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from common4 import RES, FIG
FIG.mkdir(exist_ok=True); plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 9})
L = lambda t: json.load(open(RES / f"{t}.json")) if (RES / f"{t}.json").exists() else None
BM, CAPS = [0.52, 0.72, 1, 1.5], [25, 50, 100]
def r1(b, c): return L("R1_base") if (b == 1 and c == 100) else L(f"R1_b{b:g}_c{c}")
cost = np.full((len(BM), len(CAPS)), np.nan); pv = cost.copy()
for i, b in enumerate(BM):
    best = None
    for j, c in enumerate(CAPS):          # a design found under a tighter export limit also fits a looser one
        s = r1(b, c)
        if s is None: continue
        if best is not None and best["expected_cost"] < s["expected_cost"]: s = best
        best = s; cost[i, j] = s["expected_cost"] / 1000; pv[i, j] = s["design"]["Cpv"]
fig, ax = plt.subplots(1, 2, figsize=(6.6, 2.6))
for a, Z, t, fmt in ((ax[0], cost, "Expected cost, thousand USD/yr", "{:.1f}"), (ax[1], pv, "PV built, kWp", "{:.0f}")):
    im = a.imshow(Z, cmap="Greys", aspect="auto", origin="lower", alpha=0.6)
    a.set_xticks(range(len(CAPS)), [f"{c}" for c in CAPS]); a.set_yticks(range(len(BM)), [f"{8.39*b:.2f}" for b in BM])
    a.set_xlabel("Export limit, kW"); a.set_ylabel("Buyback, BDT/kWh"); a.set_title(t, fontsize=9)
    for i in range(len(BM)):
        for j in range(len(CAPS)):
            if not np.isnan(Z[i, j]): a.text(j, i, fmt.format(Z[i, j]), ha="center", va="center", fontsize=8)
fig.tight_layout(); fig.savefig(FIG / "fig1_policy_map_R1.png", dpi=200); plt.close(fig)

# net metering: relaxed vs on/off by year, both designs
def onr(pat): fs = glob.glob(str(RES / "onoff_round" / pat)); return pd.DataFrame([json.load(open(f)) for f in fs]).set_index("year").sort_index() if fs else None
b = onr("R2_cgmin30_D_*.json"); S4 = RES.parents[1] / "stage4" / RES.name
ar = pd.read_csv(S4 / "p30_R2_nocold_years_RP.csv").set_index("year")
cg = json.load(open(S4 / "p30_R2_nocold_summary.json"))["RP_problem"]["x"]["CG"]
if b is not None:   # on/off check of the 25-year design was not repeated after the tariff update
    fig, ax = plt.subplots(figsize=(6.6, 3.1)); yr = ar.index
    ax.plot(yr, ar.loc[yr, "oper_usd"] / 1000, color="black", ls="-", marker="o", ms=3.5, lw=1.4, label=f"{cg:.0f} kW link (25-year design), pump relaxed")
    ax.plot(b.index, b.lb / 1000, color="0.45", ls="--", lw=1.6, label="30 kW link, pump relaxed")
    ax.plot(b.index, b.ub / 1000, color="black", ls=":", marker="s", ms=4, mfc="white", lw=1.4, label="30 kW link, pump on/off")
    ax.set_ylabel("Operating cost, thousand USD"); ax.set_xlabel("Weather year"); ax.legend(fontsize=7.5, frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.2))
    fig.tight_layout(); fig.savefig(FIG / "fig2_net_metering_onoff.png", dpi=300); plt.close(fig)
print("figures done")
