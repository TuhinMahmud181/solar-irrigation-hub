"""Redraw manuscript figs 5 and 7 with a colour-blind-safe palette (vivid, print-safe: blue bars, red/black/orange lines; YlOrRd and YlGnBu maps). Same data and layout as stage 4 fig1 and stage 5 fig1."""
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

# Fig 5
RES4 = load("stage4").RES; tag = "p30_R0"; S = json.load(open(RES4 / f"{tag}_summary.json"))
ws = pd.read_csv(RES4 / f"{tag}_wait_and_see.csv").set_index("year"); D = S["designs"]
fig, ax = plt.subplots(figsize=(6.3, 2.8)); ax.grid(axis="y", alpha=.3); ax.set_axisbelow(True)
ax.bar(ws.index, ws.Cpv, color="#4C9BE8", edgecolor="#1D5FA8", lw=.5, label="Best PV for that year alone (perfect foresight)")
for n, ls, col, lab in (("RP", "-", "#E63946", "Stochastic design (all 25 years)"), ("EV", "--", "#1D1D1D", "Average-year design"), ("MED", ":", "#FF9F1C", "2014 (median-year) design")):
    ax.axhline(D[n]["design"]["Cpv"], color=col, ls=ls, lw=2.2, label=f"{lab}: {D[n]['design']['Cpv']:.0f} kWp")
ax.set_ylabel("PV size, kWp"); ax.set_xlim(2000.4, 2025.6); ax.legend(fontsize=7, loc="upper left", ncol=2, framealpha=.95)
ax.set_title("PV size: each year on its own vs designs made for many years (no grid, 30 kW pump)")
fig.tight_layout(); fig.savefig(OUT / "fig5_pv_by_year.png", dpi=300); plt.close(fig)

# Fig 7
RES5 = load("stage5").RES
L = lambda t: json.load(open(RES5 / f"{t}.json")) if (RES5 / f"{t}.json").exists() else None
BM, CAPS = [0.52, 0.72, 1, 1.5], [25, 50, 100]
def r1(b, c): return L("R1_base") if (b == 1 and c == 100) else L(f"R1_b{b:g}_c{c}")
cost = np.full((len(BM), len(CAPS)), np.nan); pv = cost.copy()
for i, b in enumerate(BM):
    best = None
    for j, c in enumerate(CAPS):
        s = r1(b, c)
        if s is None: continue
        if best is not None and best["expected_cost"] < s["expected_cost"]: s = best
        best = s; cost[i, j] = s["expected_cost"] / 1000; pv[i, j] = s["design"]["Cpv"]
fig, ax = plt.subplots(1, 2, figsize=(6.6, 2.6))
for a, Z, t, fmt, cm in ((ax[0], cost, "Expected cost, thousand USD/yr", "{:.1f}", "YlOrRd"), (ax[1], pv, "PV built, kWp", "{:.0f}", "YlGnBu")):
    norm = matplotlib.colors.Normalize(np.nanmin(Z), np.nanmax(Z)); cmap = plt.get_cmap(cm)
    a.imshow(Z, cmap=cmap, norm=norm, aspect="auto", origin="lower")
    a.set_xticks(range(len(CAPS)), [f"{c}" for c in CAPS]); a.set_yticks(range(len(BM)), [f"{8.39*b:.2f}" for b in BM])
    a.set_xlabel("Export limit, kW"); a.set_ylabel("Buyback, BDT/kWh"); a.set_title(t, fontsize=9)
    for i in range(len(BM)):
        for j in range(len(CAPS)):
            if np.isnan(Z[i, j]): continue
            r, g, bb, _ = cmap(norm(Z[i, j])); lum = .299 * r + .587 * g + .114 * bb
            a.text(j, i, fmt.format(Z[i, j]), ha="center", va="center", fontsize=8, fontweight="bold", color="black" if lum > .5 else "white")
fig.tight_layout(); fig.savefig(OUT / "fig7_policy_map.png", dpi=300); plt.close(fig)
print("ok")
