"""Stage 5 switches, read from environment variables so the worker processes see them too. Imported before any
model or bound is built; it changes the stage 3 parameter dictionaries in place, once per process.
BUY_MULT  multiplies the export buyback tariff        CAP_MAX  maximum grid link (export limit), kW
FLEX=0    fixed irrigation schedule (no flexible ponding)
FIXED_LEVEL  pond depth (mm) that the fixed schedule refills to every day; default = the flexible model's own floor h_min
          (20 mm), so the two cases differ only in timing. FIXED_LEVEL=50 gives the schedule used before 22 Dec 2026
COLD_FORCE=t  cold room forced in at t tonnes       COLD_BAND=f  usable share of the 2-6 C storage band (pre-cooling)
CG_MIN=kW  grid link at least this size (and built)
MILL_FEE_MULT, MILL_SUPPLY_MULT  scale the milling fee and the paddy offered
Cost sensitivities: PV_MULT, BAT_MULT (energy and power parts), CONN_MULT (grid link, fixed and per kW),
RATE (discount rate, replaces the default of crf), OM_FRAC (annual O&M share of capital), PUMP_ETA (wire-to-water efficiency at the rated point), COLD_FEE_MULT"""
import os
from params3 import GRID, COLD, MILL, COST, PUMP
import params as _p2
if not GRID.get("_env5"):
    GRID["_env5"] = True
    GRID["buyback"] *= float(os.environ.get("BUY_MULT", "1"))
    if os.environ.get("CAP_MAX"): GRID["cap_max"] = float(os.environ["CAP_MAX"])
    MILL["fee"] *= float(os.environ.get("MILL_FEE_MULT", "1"))           # milling fee sensitivity
    sm = float(os.environ.get("MILL_SUPPLY_MULT", "1"))                 # paddy supply sensitivity
    MILL["supply"] = {k: v * sm for k, v in MILL["supply"].items()}
    COST["pv_per_kwp"] *= float(os.environ.get("PV_MULT", "1"))
    bm = float(os.environ.get("BAT_MULT", "1")); COST["bat_per_kwh"] *= bm; COST["bat_per_kw"] *= bm
    cm = float(os.environ.get("CONN_MULT", "1")); GRID["conn_fixed"] *= cm; GRID["conn_per_kw"] *= cm
    if os.environ.get("RATE"):
        COST["rate"] = float(os.environ["RATE"]); _p2.crf.__defaults__ = (COST["rate"],)
    if os.environ.get("PUMP_ETA"): PUMP["eta_rated"] = float(os.environ["PUMP_ETA"])
    COLD["fee_per_t"] *= float(os.environ.get("COLD_FEE_MULT", "1"))
    if os.environ.get("OM_FRAC"): COST["om_frac"] = float(os.environ["OM_FRAC"])   # annual O&M share of capital
FLEX = os.environ.get("FLEX", "1") != "0"
FIXED_LEVEL = float(os.environ["FIXED_LEVEL"]) if os.environ.get("FIXED_LEVEL") else None
COLD_FORCE = float(os.environ["COLD_FORCE"]) if os.environ.get("COLD_FORCE") else None
COLD_BAND = float(os.environ.get("COLD_BAND", "1"))
CG_MIN = float(os.environ["CG_MIN"]) if os.environ.get("CG_MIN") else None
