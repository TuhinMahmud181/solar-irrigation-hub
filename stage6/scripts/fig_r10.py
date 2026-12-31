"""Figs 5 and 6 (same data as stage4/results_v2, p30_R0)."""
import json
from pathlib import Path
import pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[2]; OUT = ROOT / "stage6" / "figures"; RES = ROOT / "stage4" / "results_v2"
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif"], "font.size": 11})
tag = "p30_R0"; S = json.load(open(RES / f"{tag}_summary.json")); D = S["designs"]
ws = pd.read_csv(RES / f"{tag}_wait_and_see.csv").set_index("year")
fig, ax = plt.subplots(figsize=(6.3, 3.6)); ax.grid(axis="y", alpha=.3); ax.set_axisbelow(True)
ax.bar(ws.index, ws.Cpv, color="#4C9BE8", edgecolor="#1D5FA8", lw=.5, label="Best PV for that year alone")
for n, ls, col, lab in (("RP", "-", "#E63946", "Stochastic design"), ("EV", "--", "#1D1D1D", "Average-year design"), ("MED", ":", "#FF9F1C", "2014 design")):
    ax.axhline(D[n]["design"]["Cpv"], color=col, ls=ls, lw=2.4, label=f"{lab}: {D[n]['design']['Cpv']:.0f} kWp")
ax.set_ylabel("PV size, kWp"); ax.set_xlabel("Weather year"); ax.set_xlim(2000.4, 2025.6)
ax.legend(fontsize=9.5, loc="upper left", ncol=2, framealpha=.95); ax.set_ylim(0, max(ws.Cpv) * 1.35)
fig.tight_layout(); fig.savefig(OUT / "fig5_pv_by_year.png", dpi=300); plt.close(fig)
fig, ax = plt.subplots(figsize=(6.3, 3.6)); ax.grid(alpha=.3); ax.set_axisbelow(True)
for n, mk, col, lab in (("RP", "o", "#E63946", "Stochastic design"), ("MED", "s", "#FF9F1C", "2014 design"),
                        ("WORST", "^", "#0072B2", f"{S['worst_year']} design"), ("EV", "x", "#1D1D1D", "Average-year design")):
    t = pd.read_csv(RES / f"{tag}_years_{n}.csv")
    ax.plot(t.year, t.total_usd / 1000, marker=mk, ms=5, lw=1.4, color=col, label=f"{lab} (mean {t.total_usd.mean()/1000:,.1f}k)")
ax.set_yscale("log"); ax.set_ylabel("Net cost in that year,\nthousand USD (log scale)"); ax.set_xlabel("Weather year")
ax.set_xlim(2000.4, 2025.6)
from matplotlib.ticker import FixedLocator, FixedFormatter, NullLocator
tk = [10, 20, 50, 100]; ax.yaxis.set_major_locator(FixedLocator(tk)); ax.yaxis.set_major_formatter(FixedFormatter([str(v) for v in tk])); ax.yaxis.set_minor_locator(NullLocator())
ax.legend(fontsize=9.5, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.22), frameon=False)
fig.set_size_inches(6.3, 4.0); fig.tight_layout(); fig.savefig(OUT / "fig6_cost_by_year.png", dpi=300); plt.close(fig)
print("ok")
