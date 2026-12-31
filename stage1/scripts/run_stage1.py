"""Stage 1 pipeline. Usage: python3 run_stage1.py --hourly H1 [H2 ...] --daily D1 [D2 ...] [--hourly-ts UTC|LST]
Split downloads (e.g. 2001-2012 and 2013-2025) are joined; overlapping hours are de-duplicated.
Writes processed tables to data/processed and figures to figures/."""
import sys, json, argparse
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from config import SITE, YEARS, PV, PROC, FIG, WATER
from power_io import read_power
from pv_model import pv_per_kwp
from paddy_water import et0_fao56, water_balance

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
                     "font.size": 9, "axes.grid": True, "grid.alpha": 0.3, "figure.dpi": 150})
MONTHS = list("JFMAMJJASOND")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hourly", nargs="+", required=True); ap.add_argument("--daily", nargs="+", required=True); ap.add_argument("--hourly-ts", default="UTC")
    a = ap.parse_args()
    PROC.mkdir(parents=True, exist_ok=True); FIG.mkdir(parents=True, exist_ok=True)

    def load(files, kind):
        # Files may be split by years (rows) or by parameters (columns): combine_first handles both.
        parts = [read_power(f, kind) for f in files]
        df = None; meta = {}
        for p in parts:
            x = p[0][~p[0].index.duplicated(keep="first")]
            df = x if df is None else df.combine_first(x)
            for k, v in p[1].items():
                if v is None: continue
                if isinstance(v, dict): meta.setdefault(k, {}).update(v)
                else: meta[k] = v
        return df.sort_index(), meta
    h, hm = load(a.hourly, "hourly")
    d, dm = load(a.daily, "daily")
    y0, y1 = min(YEARS), max(YEARS)            # keep the study years; UTC hours up to 06:00 of the next day cover local time
    h = h[(h.index >= pd.Timestamp(f"{y0}-01-01")) & (h.index < pd.Timestamp(f"{y1 + 1}-01-01 06:00"))]
    d = d[(d.index.year >= y0) & (d.index.year <= y1)]
    elev = dm.get("elevation") or hm.get("elevation") or 20.0
    qc = {"hourly_rows": len(h), "hourly_missing_frac": h.isna().mean().round(4).to_dict(),
          "daily_rows": len(d), "daily_missing_frac": d.isna().mean().round(4).to_dict(), "elevation_m": elev,
          "hourly_span": [str(h.index.min()), str(h.index.max())], "daily_span": [str(d.index.min()), str(d.index.max())]}
    h = h.interpolate(limit=3)               # fill short gaps only
    d = d.interpolate(limit=3)

    # --- PV
    g = pv_per_kwp(h, a.hourly_ts)
    if a.hourly_ts == "UTC":
        g.index = g.index.tz_localize("UTC").tz_convert("Etc/GMT-6").tz_localize(None)   # Bangladesh standard time, fixed UTC+6 (Asia/Dhaka would apply the 2009 daylight-saving shift)
    cnt = g.groupby(g.index.year).size()
    full = [y for y, n in cnt.items() if n >= 8700]          # drop the 6-hour stub year made by the UTC->local shift
    g = g[g.index.year.isin(full)]
    g = g.reindex(pd.date_range(f"{min(full)}-01-01", f"{max(full)}-12-31 23:00", freq="h"))
    g["t_air"] = g["t_air"].bfill().ffill(); g = g.fillna(0.0)   # missing irradiance = night hours at the edges
    g.index.name = "hour_start_local"
    g.to_csv(PROC / "pv_hourly_per_kWp.csv.gz", float_format="%.4f")
    pv_day = g["g_kw_per_kwp"].resample("D").sum().rename("pv_kWh_per_kWp")
    pv_mon = g["g_kw_per_kwp"].resample("MS").sum()
    pv_mon_tab = pv_mon.groupby([pv_mon.index.year, pv_mon.index.month]).sum().unstack()
    pv_mon_tab.to_csv(PROC / "pv_monthly_kWh_per_kWp.csv", float_format="%.1f")
    pv_year = g["g_kw_per_kwp"].groupby(g.index.year).sum()

    # --- Water
    d["ET0"] = et0_fao56(d, elev)
    wb = water_balance(d)
    wb["irr_keepup"] = water_balance(d, keep_up=True)["irr_net"]   # smooth daily need for stage 2
    wb.to_csv(PROC / "paddy_daily.csv.gz", float_format="%.3f")
    daily = pd.concat([pv_day, wb], axis=1)
    daily.to_csv(PROC / "daily_pv_water.csv.gz", float_format="%.3f")

    irr_m = wb["irr_net"].resample("MS").sum()
    irr_tab = irr_m.groupby([irr_m.index.year, irr_m.index.month]).sum().unstack()
    irr_tab.to_csv(PROC / "irrigation_monthly_mm.csv", float_format="%.1f")
    seas = []
    for s in ["boro", "aman"]:
        w = wb[wb.season == s]
        grp = w.groupby(w.index.year)
        seas.append(pd.DataFrame({"season": s, "irr_net_mm": grp.irr_net.sum(), "rain_mm": grp.rain.sum(),
                                  "rain_eff_mm": grp.rain_eff.sum(), "ETc_mm": grp.ETc.sum(), "SP_mm": grp.SP.sum()}))
    seas = pd.concat(seas); seas.index.name = "year"
    seas.to_csv(PROC / "season_water_by_year.csv", float_format="%.1f")
    et0_m = d["ET0"].resample("MS").sum(); rain_m = d["PRECTOTCORR"].resample("MS").sum()

    # --- correlation of solar and rain
    m = pd.concat([pv_mon.rename("pv"), rain_m.rename("rain")], axis=1).dropna()
    m["month"] = m.index.month
    anom = m.groupby("month").transform(lambda x: x - x.mean())
    r_monthly_anom = float(anom.pv.corr(anom.rain))
    dd = daily.dropna(subset=["pv_kWh_per_kWp", "rain"])
    r_daily = {s: float(dd[dd.season == s].pv_kWh_per_kWp.corr(dd[dd.season == s].rain)) for s in ["boro", "aman"]}
    r_daily["all"] = float(dd.pv_kWh_per_kWp.corr(dd.rain))
    ann = pd.concat([pv_year.rename("pv"), d["PRECTOTCORR"].groupby(d.index.year).sum().rename("rain")], axis=1)
    r_annual = float(ann.pv.corr(ann.rain))

    # --- figures
    fig, ax = plt.subplots(figsize=(6.5, 3))
    ax.boxplot([pv_mon_tab[c].dropna() for c in range(1, 13)], tick_labels=MONTHS, widths=0.6)
    ax.set_ylabel("PV yield (kWh/kWp per month)"); ax.set_title(f"Monthly PV yield across years {pv_mon_tab.index.min()}-{pv_mon_tab.index.max()}")
    fig.tight_layout(); fig.savefig(FIG / "fig1_pv_monthly_box.png", dpi=300); plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.5, 3)); ax2 = ax.twinx()
    ax.bar(ann.index, ann.pv, color="0.6", label="PV yield"); ax.set_ylabel("PV yield (kWh/kWp per year)")
    ax.set_ylim(ann.pv.min() * 0.9, ann.pv.max() * 1.05)
    ax2.plot(ann.index, ann.rain, "k-o", ms=3, label="Rainfall"); ax2.set_ylabel("Rainfall (mm per year)"); ax2.grid(False)
    ax.set_title("Year-to-year spread of PV yield and rainfall")
    fig.tight_layout(); fig.savefig(FIG / "fig2_annual_pv_rain.png", dpi=300); plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.5, 3))
    mean, lo, hi = irr_tab.mean(), irr_tab.quantile(0.1), irr_tab.quantile(0.9)
    ax.bar(range(1, 13), mean, color="0.55", yerr=[mean - lo, hi - mean], capsize=3, label="Mean (bars: 10th-90th percentile)")
    ax.plot(range(1, 13), et0_m.groupby(et0_m.index.month).mean(), "k--", label="ET0")
    ax.plot(range(1, 13), rain_m.groupby(rain_m.index.month).mean(), "k:", label="Rainfall")
    ax.set_xticks(range(1, 13), MONTHS); ax.set_ylabel("mm per month"); ax.legend(fontsize=7)
    ax.set_title("Net paddy irrigation requirement by month (boro + aman)")
    fig.tight_layout(); fig.savefig(FIG / "fig3_irrigation_monthly.png", dpi=300); plt.close(fig)

    fig, axs = plt.subplots(1, 2, figsize=(6.5, 2.8))
    axs[0].scatter(anom.rain, anom.pv, s=4, c="k", alpha=0.5)
    axs[0].set_xlabel("Monthly rainfall anomaly (mm)"); axs[0].set_ylabel("Monthly PV anomaly (kWh/kWp)")
    axs[0].set_title(f"Monthly anomalies, r = {r_monthly_anom:.2f}")
    clim = pd.DataFrame({"PV": pv_mon.groupby(pv_mon.index.month).mean(), "Irrigation need": irr_tab.mean().values}, index=range(1, 13))
    axs[1].plot(clim.index, clim.PV / clim.PV.max(), "k-o", ms=3, label="PV yield")
    axs[1].plot(clim.index, clim["Irrigation need"] / clim["Irrigation need"].max(), "k--s", ms=3, label="Irrigation need")
    axs[1].set_xticks(range(1, 13), MONTHS); axs[1].set_ylabel("Normalised (max = 1)"); axs[1].legend(fontsize=7)
    axs[1].set_title("Supply-demand mismatch")
    fig.tight_layout(); fig.savefig(FIG / "fig4_solar_rain_correlation.png", dpi=300); plt.close(fig)

    summary = {
        "site": SITE, "qc": qc, "pv_assumptions": PV, "water_assumptions": WATER,
        "pv_annual_kWh_per_kWp": {"mean": pv_year.mean(), "min": pv_year.min(), "max": pv_year.max(),
                                  "cv_pct": 100 * pv_year.std() / pv_year.mean(),
                                  "year_min": int(pv_year.idxmin()), "year_max": int(pv_year.idxmax())},
        "pv_monthly_mean": pv_mon_tab.mean().round(1).to_dict(),
        "pv_monthly_cv_pct": (100 * pv_mon_tab.std() / pv_mon_tab.mean()).round(1).to_dict(),
        "et0_annual_mm_mean": float(d["ET0"].groupby(d.index.year).sum().mean()),
        "rain_annual_mm": {"mean": ann.rain.mean(), "min": ann.rain.min(), "max": ann.rain.max()},
        "season_water_mean": seas.groupby("season").mean().round(0).to_dict(orient="index"),
        "season_irr_range": seas.groupby("season").irr_net_mm.agg(["min", "max"]).round(0).to_dict(orient="index"),
        "irrigation_monthly_mean_mm": irr_tab.mean().round(1).to_dict(),
        "fallow_share_of_pv_pct": 100 * float(dd[dd.season == "fallow"].pv_kWh_per_kWp.sum() / dd.pv_kWh_per_kWp.sum()),
        "corr": {"monthly_anomaly_pv_rain": r_monthly_anom, "daily_pv_rain": r_daily, "annual_pv_rain": r_annual},
    }
    json.dump(summary, open(PROC / "stage1_summary.json", "w"), indent=1, default=float)
    print(json.dumps(summary, indent=1, default=lambda x: round(float(x), 3)))

if __name__ == "__main__":
    main()
