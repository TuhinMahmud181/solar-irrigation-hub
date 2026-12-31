"""Redraw manuscript fig 3 (net paddy irrigation by month) in bright colours; same data as stage 1 fig3."""
from pathlib import Path
import pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[2]; P = ROOT / "stage1" / "data" / "processed"
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif"], "font.size": 9})
irr = pd.read_csv(P / "irrigation_monthly_mm.csv", index_col=0)
d = pd.read_csv(P / "daily_pv_water.csv.gz", index_col=0, parse_dates=True)
et0_m = d["ET0"].resample("MS").sum(); rain_m = d["rain"].resample("MS").sum()
et0 = et0_m.groupby(et0_m.index.month).mean(); rain = rain_m.groupby(rain_m.index.month).mean()
mean, lo, hi = irr.mean(), irr.quantile(0.1), irr.quantile(0.9)
x = range(1, 13); MONTHS = list("JFMAMJJASOND")
fig, ax = plt.subplots(figsize=(6.5, 3)); ax.grid(axis="y", alpha=.3); ax.set_axisbelow(True)
ax.bar(x, mean.values, color="#2E8B57", edgecolor="#1E5E3A", lw=.5, yerr=[(mean - lo).values, (hi - mean).values],
       error_kw=dict(ecolor="#264653", lw=1.2, capsize=3), label="Net irrigation, mean (whiskers: 10th-90th percentile)")
ax.plot(x, et0.values, color="#E76F51", ls="--", lw=2.2, marker="o", ms=3.5, label="ET0")
ax.plot(x, rain.values, color="#1D5FA8", ls=":", lw=2.4, marker="s", ms=3.5, label="Rainfall")
ax.set_xticks(list(x), MONTHS); ax.set_ylabel("mm per month"); ax.legend(fontsize=7, framealpha=.95)
ax.set_title("Net paddy irrigation requirement by month (boro + aman)")
fig.tight_layout(); fig.savefig(ROOT / "stage6" / "figures" / "fig3_irrigation_monthly.png", dpi=300); plt.close(fig)
print(mean.round(0).tolist(), et0.round(0).tolist()[:4], rain.round(0).tolist()[6])
