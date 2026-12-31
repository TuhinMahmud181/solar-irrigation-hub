"""Daily FAO-56 Penman-Monteith ET0, rice crop calendar and a rule-based paddy water balance.
The water balance gives a reference (non-optimised) irrigation schedule; stage 3 replaces the rule with
ponding-depth decisions in the MILP and reuses ET0, Kc, rain and S&P from here."""
import numpy as np, pandas as pd
from config import SITE, KC, SEASONS, WATER

def et0_fao56(d, elev):
    """d: daily frame with T2M_MAX, T2M_MIN, (T2MDEW or RH2M), WS2M, ALLSKY_SFC_SW_DWN, PS (kPa). Returns mm/d."""
    tmax, tmin = d["T2M_MAX"], d["T2M_MIN"]
    tmean = (tmax + tmin) / 2
    rs = d["ALLSKY_SFC_SW_DWN"].copy()
    if rs.mean() < 10:                      # kWh/m2/d (RE community) -> MJ/m2/d
        rs = rs * 3.6
    P = d["PS"] if "PS" in d else 101.3 * ((293 - 0.0065 * elev) / 293) ** 5.26          # FAO-56 Eq. 7
    gamma = 0.665e-3 * P                                                                    # Eq. 8
    e0 = lambda T: 0.6108 * np.exp(17.27 * T / (T + 237.3))                                 # Eq. 11
    es = (e0(tmax) + e0(tmin)) / 2                                                          # Eq. 12
    ea = e0(d["T2MDEW"]) if "T2MDEW" in d else d["RH2M"] / 100 * es                         # Eq. 14 (or RH-mean, Eq. 19)
    delta = 4098 * e0(tmean) / (tmean + 237.3) ** 2                                         # Eq. 13
    J = d.index.dayofyear.to_numpy()
    phi = np.radians(SITE["lat"])
    dr = 1 + 0.033 * np.cos(2 * np.pi * J / 365)                                            # Eq. 23
    dec = 0.409 * np.sin(2 * np.pi * J / 365 - 1.39)                                        # Eq. 24
    ws = np.arccos(-np.tan(phi) * np.tan(dec))                                              # Eq. 25
    Ra = 24 * 60 / np.pi * 0.0820 * dr * (ws * np.sin(phi) * np.sin(dec) + np.cos(phi) * np.cos(dec) * np.sin(ws))  # Eq. 21
    Rso = (0.75 + 2e-5 * elev) * Ra                                                         # Eq. 37
    Rns = (1 - 0.23) * rs                                                                   # Eq. 38
    sig = 4.903e-9
    Rnl = sig * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2 * (0.34 - 0.14 * np.sqrt(ea)) \
          * (1.35 * np.clip(rs / Rso, 0.25, 1.0) - 0.35)                                    # Eq. 39
    Rn = Rns - Rnl
    u2 = d["WS2M"]
    et0 = (0.408 * delta * Rn + gamma * 900 / (tmean + 273) * u2 * (es - ea)) / (delta + gamma * (1 + 0.34 * u2))  # Eq. 6
    return et0.clip(lower=0).rename("ET0")

def kc_curve(L):
    """FAO-56 piecewise-linear Kc by day of the field period (Fig. 25 construction)."""
    Li, Ld, Lm, Ll = L
    k = np.empty(sum(L))
    k[:Li] = KC["ini"]
    k[Li:Li + Ld] = np.linspace(KC["ini"], KC["mid"], Ld, endpoint=False)
    k[Li + Ld:Li + Ld + Lm] = KC["mid"]
    k[Li + Ld + Lm:] = np.linspace(KC["mid"], KC["end"], Ll)
    return k

def season_frames(index):
    """Per day: season label, phase (prep/field/fallow), Kc. Boro of year Y is transplanted in Feb of Y."""
    cal = pd.DataFrame(index=index, data={"season": "fallow", "phase": "fallow", "Kc": np.nan, "day_in_field": np.nan})
    for yr in sorted(set(index.year)):
        for name, s in SEASONS.items():
            tp = pd.Timestamp(f"{yr}-{s['transplant']}")
            prep = pd.date_range(tp - pd.Timedelta(days=s["prep_days"]), periods=s["prep_days"])
            field = pd.date_range(tp, periods=sum(s["L"]))
            prep, field = prep[prep.isin(index)], field[field.isin(index)]
            cal.loc[prep, ["season", "phase"]] = [name, "prep"]
            kc = kc_curve(s["L"])
            pos = (field - tp).days
            cal.loc[field, "season"] = name
            cal.loc[field, "phase"] = "field"
            cal.loc[field, "Kc"] = kc[pos]
            cal.loc[field, "day_in_field"] = pos
    return cal

def water_balance(d, keep_up=False):
    """d: daily frame with ET0 and PRECTOTCORR (mm/d). Returns daily table with net irrigation need (mm/d).
    keep_up=True refills to h_high every day (smooth daily need, used as the stage 2 demand); False uses the
    farmer-style refill rule h_low -> h_high (lumpy, fewer irrigation days)."""
    cal = season_frames(d.index)
    out = pd.concat([d[["ET0"]], d["PRECTOTCORR"].rename("rain"), cal], axis=1)
    out["ETc"] = out["Kc"] * out["ET0"]
    W = WATER
    irr = np.zeros(len(out)); h = np.zeros(len(out)); spill = np.zeros(len(out)); sp = np.zeros(len(out))
    hcur = 0.0
    seas_len = {k: sum(v["L"]) for k, v in SEASONS.items()}
    for i, (ts, r) in enumerate(out.iterrows()):
        rain = 0.0 if np.isnan(r.rain) else r.rain
        if r.phase == "prep":
            ndays = SEASONS[r.season]["prep_days"]
            need = (W["SAT"] + W["h_prep"]) / ndays + W["Eo_factor"] * r.ET0 + W["SP"]
            irr[i] = max(0.0, need - rain)
            spill[i] = max(0.0, rain - need)
            sp[i] = W["SP"]
            hcur = W["h_prep"]
        elif r.phase == "field":
            sp[i] = W["SP"]
            hcur = hcur + rain - r.ETc - W["SP"]
            if hcur > W["h_bund"]:
                spill[i] = hcur - W["h_bund"]; hcur = W["h_bund"]
            drained = r.day_in_field >= seas_len[r.season] - W["dry_end"]
            if not drained and hcur < (W["h_high"] if keep_up else W["h_low"]):
                irr[i] = W["h_high"] - hcur; hcur = W["h_high"]
            hcur = max(hcur, 0.0) if drained else hcur
        else:
            hcur = 0.0
        h[i] = hcur
    out["SP"] = sp; out["irr_net"] = irr; out["h_pond"] = h; out["spill"] = spill
    out["rain_eff"] = np.where(out.phase != "fallow", out["rain"] - out["spill"], 0.0)
    return out
