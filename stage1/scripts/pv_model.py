"""Hourly DC output per kWp, g(t), from NASA POWER hourly irradiance (pvlib)."""
import numpy as np, pandas as pd, pvlib
from config import SITE, PV

def pv_per_kwp(h, time_standard="UTC"):
    """h: hourly frame with ALLSKY_SFC_SW_DWN, ALLSKY_SFC_SW_DNI, ALLSKY_SFC_SW_DIFF (W/m2 hour means), T2M, WS2M.
    POWER hourly stamps mark the start of the hour; solar geometry is taken at mid-hour."""
    idx = h.index
    if time_standard == "UTC":
        idx = idx.tz_localize("UTC")
    else:                                    # POWER 'LST' = local solar standard time, UTC+6 at 90 E ~ Bangladesh
        idx = idx.tz_localize("Etc/GMT-6")
    mid = idx + pd.Timedelta(minutes=30)
    loc = pvlib.location.Location(SITE["lat"], SITE["lon"])
    sp = loc.get_solarposition(mid)
    ghi = h["ALLSKY_SFC_SW_DWN"].clip(lower=0).to_numpy()
    dhi = h["ALLSKY_SFC_SW_DIFF"].clip(lower=0).to_numpy()
    if "ALLSKY_SFC_SW_DNI" in h and h["ALLSKY_SFC_SW_DNI"].notna().mean() > 0.9:
        dni = h["ALLSKY_SFC_SW_DNI"].clip(lower=0).to_numpy()
    else:                                    # closure: DNI = (GHI - DHI)/cos(zenith)
        dni = pvlib.irradiance.dni(ghi, dhi, sp["zenith"].to_numpy())
    dni = np.nan_to_num(np.where(sp["apparent_elevation"].to_numpy() > 1, dni, 0.0))
    dni_extra = pvlib.irradiance.get_extra_radiation(mid).to_numpy()
    am = pvlib.atmosphere.get_relative_airmass(sp["apparent_zenith"].to_numpy())
    poa = pvlib.irradiance.get_total_irradiance(
        PV["tilt"], PV["azimuth"], sp["apparent_zenith"].to_numpy(), sp["azimuth"].to_numpy(),
        dni, ghi, dhi, dni_extra=dni_extra, airmass=am, albedo=PV["albedo"], model="perez")
    poa_g = np.nan_to_num(np.asarray(poa["poa_global"], float)).clip(min=0)
    prm = pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"][PV["temp_model"]]
    tcell = pvlib.temperature.sapm_cell(poa_g, h["T2M"].to_numpy(), h["WS2M"].to_numpy(), **prm)
    pdc = pvlib.pvsystem.pvwatts_dc(poa_g, tcell, 1.0, PV["gamma_pdc"])          # kW per kWp
    g = np.clip(pdc * (1 - PV["losses_pct"] / 100), 0, None)
    out = pd.DataFrame({"ghi": ghi, "poa": poa_g, "t_air": h["T2M"].to_numpy(), "t_cell": tcell, "g_kw_per_kwp": g}, index=h.index)
    out.index.name = f"hour_start_{time_standard}"
    return out
