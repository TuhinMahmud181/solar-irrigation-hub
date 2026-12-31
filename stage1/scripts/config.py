"""Stage 1 settings: case site, PV system and paddy assumptions.
Every value marked ASSUMPTION is a modelling choice to be checked/cited in the paper."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
import os
PROC = Path(os.environ.get("STAGE1_PROC", ROOT / "data" / "processed"))   # override for test runs
FIG = Path(os.environ.get("STAGE1_FIG", ROOT / "figures"))

# --- Case site: Tanore upazila, Rajshahi, high Barind tract (boro rice on deep-tubewell groundwater)
SITE = dict(name="Tanore, Rajshahi (Barind tract)", lat=24.62, lon=88.55, tz="Asia/Dhaka")
YEARS = (2001, 2025)            # NASA POWER hourly data start in 2001

# --- PV array (per 1 kWp DC)
PV = dict(
    tilt=24.0,                  # ASSUMPTION: tilt = latitude (fixed, south-facing)
    azimuth=180.0,
    albedo=0.20,
    gamma_pdc=-0.0037,          # 1/K, mono c-Si (PVWatts v5 default)
    temp_model="open_rack_glass_polymer",  # SAPM cell-temperature model (pvlib)
    losses_pct=14.08,           # PVWatts v5 default (soiling, wiring, mismatch, LID, availability...), excludes inverter
    inv_eff=0.96,               # applied later in the MILP as eta_inv, not inside g(t)
)

# --- Paddy crop calendar (field period) and FAO-56 crop coefficients (Table 12, rice)
KC = dict(ini=1.05, mid=1.20, end=0.90)   # FAO-56 Table 12 (Kc_end 0.90-0.60; 0.90 used for harvest at maturity, ASSUMPTION)
SEASONS = {
    # transplant (MM-DD), stage lengths ini/dev/mid/late in days. ASSUMPTION based on BRRI dhan28/29 boro
    # prep_days = land preparation staggered over the command area (ASSUMPTION).
    # (transplanting late Jan-Feb, maturity late Apr-May; Maniruzzaman et al. 2019) and BRRI dhan49 T-aman.
    "boro": dict(transplant="02-01", L=(20, 25, 40, 20), prep_days=30),
    "aman": dict(transplant="07-15", L=(20, 30, 40, 20), prep_days=20),
}
WATER = dict(
    SP=2.5,          # mm/d seepage+percolation, NW Bangladesh range 2.0-2.6 (Maniruzzaman et al. 2019, BRRI)  ASSUMPTION for Barind clay
    SAT=200.0,       # mm to saturate the root zone before puddling (FAO CROPWAT land-preparation default) ASSUMPTION
    h_prep=50.0,     # mm standing water established at transplanting
    h_low=20.0,      # mm refill trigger (rule-based reference schedule)
    h_high=50.0,     # mm refill target
    h_bund=100.0,    # mm bund height; excess rain spills
    dry_end=10,      # days before harvest with no irrigation (field drained)
    Eo_factor=1.1,   # open-water evaporation = 1.1 ET0 during land preparation (CROPWAT) ASSUMPTION
)
