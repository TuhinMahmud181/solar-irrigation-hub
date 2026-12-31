"""Stage 3 parameters (process superstructure). Reuses stage 2 parameters for pump, PV and battery.
Every value has a source or is marked PLACEHOLDER (a stated assumption, see Table 2 of the paper)."""
import sys, os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "stage2" / "scripts"))
from params import SITE, RHO_G_KWH, PUMP_KW, PUMP, BAT, COST, ETA_INV, crf   # noqa: E402
STAGE1 = Path(os.environ.get("STAGE1_PROC", ROOT.parent / "stage1" / "data" / "processed"))
RES, FIG = ROOT / "results", ROOT / "figures"

BDT_PER_USD = 124.74 if os.environ.get("COSTSET", "v1") == "v2" else 122.0   # v2: Bangladesh Bank rate (cost table)
#                 # PLACEHOLDER exchange rate (check Bangladesh Bank rate for the cost year)
B = lambda tk: tk / BDT_PER_USD      # BDT -> USD

WATER3 = dict(h_min=20.0,            # mm, lower ponding limit in flexible mode (continuous-flooding practice) PLACEHOLDER
              h_bund=100.0, h_start=50.0,
              short_penalty=1000.0,
              water_cost=0.002)      # USD per m3 pumped: small charge standing in for the unpriced groundwater (Barind aquifer stress); stops the model pumping surplus water just because PV is free PLACEHOLDER  # USD per mm of ponding shortfall over the whole command area (makes the floor effectively hard)

GRID = dict(
    buyback=B(8.39 if os.environ.get("COSTSET", "v1") == "v2" else 4.36),   # BDT/kWh. The 2020 SIP grid-integration guideline (cl. 3.3B) pays exports at the BERC 33 kV bulk rate of the utility; v2 uses the national average bulk tariff set by BERC on 3 Jun 2026 (8.39) as a proxy; 4.36 (Mitra and Mukherji 2022, BREB) kept as the historical reference via BUY_MULT
    demand_charge=B(42.0) * 12,      # USD per kW per year: LT-B irrigation demand charge 42 BDT/kW/month (BERC 3 Jun 2026); charged on the link (sanctioned load) in R2 only, where the hub imports
    import_tariff=B(6.04),           # BDT/kWh agricultural irrigation tariff from June 2026 (Dhaka Tribune, 3 Jun 2026)
    conn_fixed=3000.0, conn_per_kw=(300.0 if os.environ.get("COSTSET", "v1") == "v2" else 50.0), cap_max=100.0,   # USD, USD/kW, kW: PLACEHOLDER (transformer, meter, line)
    life=20, irrigation_priority=False,
    r2_net_zero=True)                # R2: annual imports <= annual exports (without it the model buys all energy at the subsidised tariff)

MILL = dict(
    e_kwh_per_t=25.0,                # kWh per t paddy, small huller/husker PLACEHOLDER (supplier datasheets / energy audits)
    fee=B(2680.0 if os.environ.get("COSTSET", "v1") == "v2" else 1000.0),                   # BDT per t paddy milled (Tk 1/kg) PLACEHOLDER (local milling charge)
    var_cost=B(250.0),               # BDT per t labour and wear PLACEHOLDER
    capex_fixed=2000.0, capex_per_tph=3000.0, cap_max=3.0, life=10,   # USD, USD per t/h, t/h: PLACEHOLDER
    hours=(8, 17),                   # local operating hours [start, end)
    stock_max=150.0,                 # t paddy store PLACEHOLDER
    supply={"boro": 300.0, "aman": 200.0},   # t paddy offered by the village catchment per season PLACEHOLDER
    window_days=30)                  # offers arrive over 30 days after harvest

COLD = dict(
    fee_per_t=B(6000.0 if os.environ.get("COSTSET", "v1") == "v2" else 8000.0),             # BDT per t per season: Tk 8/kg potato rent set by the Bangladesh Cold Storage Association for 2025 (Financial Express, 4 Feb 2025)
    supply_t=200.0,                  # t potatoes offered for storage PLACEHOLDER
    season=("03-01", "10-31"),       # storage season; loading in March, withdrawal 1 Jun-31 Oct (8 months, ASSUMPTION)
    load_end="03-31", withdraw=("06-01", "10-31"),
    T_max=6.0, T_min=2.0,            # deg C storage band for table potato ASSUMPTION
    c_th=1.5,                        # kWh/K per t of capacity: product (cp ~3.5 kJ/kg K) plus room mass PLACEHOLDER
    ua=0.001,                        # kW/K per t of capacity: U ~0.3 W/m2K over ~3 m2 envelope per t (small insulated room) PLACEHOLDER
    q_resp=0.01,                     # kW per t stored (respiration ~10 W/t at 4 C) PLACEHOLDER
    field_heat=20.0,                 # kWh per t loaded (cool 25 -> 4 C, cp 3.5 kJ/kg K)
    p_spec=0.1,                      # kW electrical compressor capacity per t capacity PLACEHOLDER
    carnot_frac=0.45, dT_evap=8.0, dT_cond=10.0,   # COP = frac * Te/(Tc - Te) PLACEHOLDER
    capex_fixed=5000.0, capex_per_t=600.0, cap_max=300.0, life=15)    # USD PLACEHOLDER
