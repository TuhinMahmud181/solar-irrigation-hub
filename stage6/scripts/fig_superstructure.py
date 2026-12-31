"""Fig. 1: superstructure of the solar irrigation hub (drawn, no data)."""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from pathlib import Path
plt.rcParams["font.family"] = "serif"
fig, ax = plt.subplots(figsize=(11, 5.6)); ax.set_xlim(0, 13.3); ax.set_ylim(0, 6.2); ax.axis("off")
FS = 13
def box(x, y, w, h, t, dashed=False, fill="white"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.05", fc=fill, ec="black", lw=1.8, ls="--" if dashed else "-"))
    ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=FS)
def arr(x1, y1, x2, y2, both=False):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="<->" if both else "->", lw=1.8, mutation_scale=18))
box(0.1, 4.4, 2.4, 1.3, "Weather year $s$\n(NASA POWER,\n2001–2025)", fill="#eeeeee")
box(3.0, 4.5, 1.9, 1.1, "PV array\n$C_{PV}$")
box(3.0, 2.6, 1.9, 1.1, "Battery\n$E_B$, $P_B$", dashed=True)
box(5.5, 3.5, 1.15, 1.0, "DC/AC\nbus")
box(7.4, 4.85, 3.0, 1.05, "Pump $k$ (catalogue)\non/off, $P^{min}$–$P^{rated}$")
box(7.4, 3.5, 3.0, 1.05, "Rice mill $z_M$, $C_M$\n+ paddy store", dashed=True)
box(7.4, 2.15, 3.0, 1.05, "Cold room $z_C$, $C_C$\n(2–6 °C band)", dashed=True)
box(7.4, 0.8, 3.0, 1.05, "Grid link $z_G$, $C_G$\nR0 / R1 / R2", dashed=True)
box(11.0, 4.6, 2.2, 1.5, "Paddy field\n(10 ha),\ndepth $h_d$,\nboro + aman", fill="#eeeeee")
arr(2.5, 5.05, 3.0, 5.05); arr(4.9, 5.05, 5.5, 4.2); arr(4.9, 3.15, 5.5, 3.75, both=True)
for y in (5.35, 4.0, 2.65): arr(6.65, 4.0, 7.4, y)
arr(6.65, 3.8, 7.4, 1.3, both=True)
arr(10.45, 5.37, 11.0, 5.37)
ax.text(10.47, 5.55, "$Q_t$", fontsize=FS - 1)
ax.text(0.1, 2.25, "First stage (here and now):\npump, $C_{PV}$, $E_B$, $P_B$,\nbuild $z$ and size $C_M$, $C_C$, $C_G$\n\nSecond stage (each year $s$):\nhourly dispatch, ponding,\nstocks, cooling, export/import", fontsize=FS - 1.5, va="top")
ax.text(7.4, 0.3, "dashed: optional units chosen by the optimiser", fontsize=FS - 2, style="italic")
out = Path(__file__).resolve().parents[1] / "figures" / "fig1_superstructure.png"
fig.savefig(out, dpi=300, bbox_inches="tight"); print(out)
