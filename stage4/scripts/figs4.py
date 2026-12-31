"""Stage 4 figures from results/ (main run p30_R0)."""
import json, glob
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from common4 import RES, FIG
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif"], "font.size": 9, "axes.grid": True, "grid.alpha": .3})
FIG.mkdir(exist_ok=True)
tag = "p30_R0"; S = json.load(open(RES / f"{tag}_summary.json"))
ws = pd.read_csv(RES / f"{tag}_wait_and_see.csv").set_index("year")
D = S["designs"]
# fig 1: PV size each year would want on its own, against the designs
fig, ax = plt.subplots(figsize=(6.3, 2.8))
ax.bar(ws.index, ws.Cpv, color="0.75", label="Best PV for that year alone (perfect foresight)")
for n, ls, lab in (("RP", "-", "Stochastic design (all 25 years)"), ("EV", "--", "Average-year design"), ("MED", ":", "2014 (median-year) design")):
    ax.axhline(D[n]["design"]["Cpv"], color="k", ls=ls, lw=1.2, label=f"{lab}: {D[n]['design']['Cpv']:.0f} kWp")
ax.set_ylabel("PV size, kWp"); ax.set_xlim(2000.4, 2025.6); ax.legend(fontsize=7, loc="upper left", ncol=2)
ax.set_title("PV size: each year on its own vs designs made for many years (no grid, 30 kW pump)")
fig.tight_layout(); fig.savefig(FIG / "fig1_pv_by_year.png", dpi=200); plt.close(fig)
# fig 2: annual cost of each design in each year
fig, ax = plt.subplots(figsize=(6.3, 2.9))
for n, mk, lab in (("RP", "o", "Stochastic"), ("MED", "s", "2014 design"), ("WORST", "^", f"{S['worst_year']} design"), ("EV", "x", "Average-year design")):
    t = pd.read_csv(RES / f"{tag}_years_{n}.csv")
    ax.plot(t.year, t.total_usd / 1000, marker=mk, ms=3, lw=.8, label=f"{lab} (mean {t.total_usd.mean()/1000:,.1f}k)")
ax.set_yscale("log"); ax.set_ylabel("Net cost in that year, thousand USD (log)"); ax.legend(fontsize=7, ncol=2)
ax.set_title("Cost of each design in each weather year" + ("" if RES.name == "results_v2" else " (placeholder costs)"))
fig.tight_layout(); fig.savefig(FIG / "fig2_cost_by_year.png", dpi=200); plt.close(fig)
# fig 3: convergence of the decomposition
h = pd.DataFrame(S["convergence_RP"])
fig, ax = plt.subplots(figsize=(6.3, 2.4))
ax.plot(h.it, h.ub / 1000, "o-", ms=3, lw=.8, label="Expected cost of the design tried")
ax.plot(h.it, h.best / 1000, "-", lw=1.4, color="k", label="Best design so far")
ax.plot(h.it, h.lb_box / 1000, "s--", ms=3, lw=.8, label="Lower bound inside the trust region")
ax.set_ylim(min(h.lb_box.min(), h.best.min()) / 1000 - 1, h.best.iloc[0] / 1000 + 3)
ax.set_xlabel("Iteration"); ax.set_ylabel("Thousand USD/yr"); ax.legend(fontsize=7)
ax.set_title(f"Decomposition progress, stochastic problem (final gap {100*S['RP_problem']['gap']:.2f}%)")
fig.tight_layout(); fig.savefig(FIG / "fig3_convergence.png", dpi=200); plt.close(fig)
# fig 4: unmet water by year, relaxed pump vs on/off pump
on = [json.load(open(f)) for f in glob.glob(str(RES / "onoff" / f"{tag}_RP_*.json"))]
if on:
    on = pd.DataFrame(on).set_index("year").sort_index(); rp = pd.read_csv(RES / f"{tag}_years_RP.csv").set_index("year")
    fig, ax = plt.subplots(figsize=(6.3, 2.4)); wdt = .4
    ax.bar(rp.index - wdt / 2, rp.unmet_prep_m3, wdt, color="0.6", label="Pump on/off relaxed (used in the optimisation)")
    ax.bar(on.index + wdt / 2, on.unmet_prep_m3, wdt, color="0.2", label="Pump on/off as binaries (check)")
    ax.set_ylabel("Land-prep water not delivered, m³"); ax.legend(fontsize=7); ax.set_xlim(2000.4, 2025.6)
    ax.set_title("Water the stochastic design cannot deliver, by year")
    fig.tight_layout(); fig.savefig(FIG / "fig4_unmet_by_year.png", dpi=200); plt.close(fig)
print("figures done")
