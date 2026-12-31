"""Stage 2 parameters. Values marked PLACEHOLDER are stated assumptions (see Table 2 of the paper)."""
from pathlib import Path
import os
ROOT = Path(__file__).resolve().parents[1]
STAGE1 = Path(os.environ.get("STAGE1_PROC", ROOT.parent / "stage1" / "data" / "processed"))
RES, FIG = ROOT / "results", ROOT / "figures"

SITE = dict(area_ha=10.0,          # command area, PLACEHOLDER (typical SIP command area to confirm from IDCOL/BMDA data)
            head_m=35.0,           # total dynamic head for a Barind deep tubewell in the dry season, PLACEHOLDER
            eta_app=0.80)          # conveyance + field application efficiency (buried pipe), PLACEHOLDER
RHO_G_KWH = 1000 * 9.81 / 3.6e6    # kWh per m3 per m of head

# Pump catalogue: rated electrical power (kW). Linear hydraulics Q = c_k (P - P0_k u), P in [Pmin_k u, Prated_k u]
PUMP_KW = [5.5, 7.5, 11.0, 15.0, 18.5, 22.0, 30.0, 37.0, 45.0]
PUMP = dict(eta_rated=0.55,        # wire-to-water efficiency at rated point, PLACEHOLDER (datasheet)
            p0_frac=0.15,          # zero-flow intercept as share of rated power (gives ~0.32 efficiency at minimum power)
            pmin_frac=0.30)        # minimum running power (VFD lower limit), PLACEHOLDER

BAT = dict(eta_ch=0.95, eta_dis=0.95, soc0_frac=0.5)

COST = dict(  # USD, PLACEHOLDER values for the base model only
    pv_per_kwp=650.0, bat_per_kwh=300.0, bat_per_kw=150.0,
    pump_fixed=1500.0, pump_per_kw=250.0,
    om_frac=0.015, rate=0.10, life=dict(pv=20, bat=10, pump=10))
# COSTSET=v2 (17 Dec 2026): sourced values from stage6/costs/Cost_data_table (battery 200 USD/kWh; the 100 USD/kW
# power part is an assumed split). Default v1 keeps the original placeholder values.
COSTSET = os.environ.get("COSTSET", "v1")
if COSTSET == "v2":
    COST.update(bat_per_kwh=200.0, bat_per_kw=100.0)
ETA_INV = 0.96                     # PV inverter efficiency, array DC output to the AC bus; applied once, to PV only (pump losses are in eta_rated)

def crf(n, r=COST["rate"]):
    return r * (1 + r) ** n / ((1 + r) ** n - 1)
