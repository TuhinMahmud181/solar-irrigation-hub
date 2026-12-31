# Solar irrigation hub: two-stage stochastic superstructure model

Code and data for the paper "Stochastic superstructure optimisation of a solar irrigation hub with rice milling, potato cold storage and grid export: a 25-year case study in the Barind tract of Bangladesh" (submitted).

The model designs a solar irrigation pump (SIP) hub at Tanore, Rajshahi, Bangladesh (24.62° N, 88.55° E): the first stage sizes the PV array, battery, optional rice mill, potato cold room and grid link; the second stage optimises hourly operation (8,760 h) in each of 25 weather years (2001–2025). It is solved with Pyomo and HiGHS by a multi-cut L-shaped decomposition with a box trust region.

## Requirements

Python 3.11 or newer (tested with 3.13 on Linux) and the packages in `requirements.txt`:

    pip install -r requirements.txt

HiGHS is installed with `highspy`; no commercial solver is needed. The full 25-year runs use 4 worker processes and take from about 10 minutes to a few hours each on a normal computer.

## Unpack the data first

The weather data and all stored results (about 1,050 small files) are packed in `data_and_results.zip`, so that the repository stays small. Unpack it in this folder before running anything; the files go into their `stage1` to `stage6` folders:

    python3 -m zipfile -e data_and_results.zip .

## Quick check (about three minutes)

From this folder:

    COSTSET=v2 python3 checks/quick_check.py

It re-evaluates the stored no-grid and paid-export designs on all 25 weather years and compares every year's operating cost with the stored results. Expected output: 14,019 USD/yr without a grid (159 kWp, 126 kWh), 4,790 USD/yr with paid export (216 kWp, 101 kWh, 77 kW link) and 5,128 USD/yr with paid export at the assumed 8.13 BDT/kWh (210 kWp, 102 kWh, 74 kW), as in Section 6.3 of the paper, with yearly differences of 0.00 USD.

## Folder layout

| Folder | Contents |
|---|---|
| `stage1` | Weather processing: PV output per kWp (pvlib), FAO-56 crop water and paddy irrigation need. `data/raw` holds the NASA POWER files; `data/processed` the derived hourly and daily inputs used by all later stages. |
| `stage2` | Single-year pump, PV and battery model and the shared cost and pump parameters (`params.py`). |
| `stage3` | Single-year superstructure with ponding, rice mill, cold room and grid regimes (`model3.py`, `params3.py`); `results/real_summary.json` gives the starting designs for stage 4. |
| `stage4` | Two-stage stochastic model over 25 years (`model4.py`), L-shaped decomposition (`bend4.py`), main driver `run_stage4.py`. Stored results in `results_v2`. |
| `stage5` | Experiments with the five-year design method (`run5.py`): flexibility, mill, cold room, tariff and export limit, net metering, cost sensitivities. Stored results in `results_v2`. |
| `stage6` | Rolling-horizon check, end values, leap-day and daily-offset checks, and the manuscript figures. Stored rolling-horizon results in `rolling`. |
| `checks` | `quick_check.py`. |

`COSTSET=v2` selects the cost set used in the paper; set it for every run in stages 4 to 6. All other options are environment variables listed at the top of `stage5/scripts/env5.py` (for example `BUY_MULT`, `CAP_MAX`, `FLEX`, `FIXED_LEVEL`, `NO_COLD`, `PV_MULT`, `BAT_MULT`, `RATE`, `OM_FRAC`, `PUMP_ETA`). The model's base buyback is 8.39 BDT/kWh; `BUY_MULT=0.991955` gives the NESCO rate of 8.3225 BDT/kWh used as the base in the paper, `BUY_MULT=0.864124` gives 7.25 BDT/kWh, and `BUY_MULT=0.969491` gives 8.13 BDT/kWh, an assumed NESCO rate after BERC's August 2026 cut in the average bulk tariff (8.3225 × 8.20/8.39).

## Run order

Each command is run from the `scripts` folder of its stage.

1. Stage 1 (seconds):

       python3 run_stage1.py --hourly ../data/raw/hourly_ALLSKY_SFC_SW_DWN_2001-2026.csv ../data/raw/hourly_DNI_DIFF_2001-2026.csv ../data/raw/hourly_T2M_WS2M_2001-2026.csv --daily ../data/raw/daily_2001-2026.csv --hourly-ts UTC

   This rewrites `stage1/data/processed` (identical to the stored files).
2. Stage 2: `python3 run_stage2.py --tag real` (single-year pump catalogue).
3. Stage 3: `python3 run_stage3.py --tag real` (single-year superstructure cases; Section 6.1). This rewrites `stage3/results/real_*`, whose summary gives the starting designs of stage 4.
4. Stage 4, main stochastic designs:

       COSTSET=v2 python3 run_stage4.py --pump 30 --regime R0 --extras
       COSTSET=v2 BUY_MULT=0.991955 python3 run_stage4.py --pump 30 --regime R1     # output tag p30_R1; stored as p30_R1_b832
       COSTSET=v2 BUY_MULT=0.864124 python3 run_stage4.py --pump 30 --regime R1     # stored as p30_R1_b725
       COSTSET=v2 BUY_MULT=0.969491 python3 run_stage4.py --pump 30 --regime R1     # stored as p30_R1_b813 (assumed 8.13 BDT/kWh)
       COSTSET=v2 NO_COLD=1 python3 run_stage4.py --pump 30 --regime R2
       COSTSET=v2 NO_COLD=1 python3 run_stage4.py --pump 18.5 --regime R0           # and 22, 37, 45 (Table 6)
       COSTSET=v2 NO_COLD=1 PEN_MULT=0.25 python3 run_stage4.py --pump 30 --regime R0   # and PEN_MULT=4 (Table 4)
       COSTSET=v2 python3 onoff_check.py p30_R0 RP 2001                              # on/off check, one year at a time

5. Stage 5, experiments (five representative years, evaluated on 25), for example:

       COSTSET=v2 NO_COLD=1 python3 run5.py --tag R0_base --regime R0
       COSTSET=v2 NO_COLD=1 FLEX=0 python3 run5.py --tag R0_fixed20 --regime R0
       COSTSET=v2 NO_COLD=1 BUY_MULT=0.991955 CAP_MAX=50 python3 run5.py --tag R1_b0.992_c50 --regime R1
       COSTSET=v2 NO_COLD=1 OM_FRAC=0.01 python3 run5.py --tag R0_sens_om1 --regime R0

   The tag of each stored result in `stage5/results_v2` names its settings.
6. Stage 6, rolling horizon (one design, one year, two-day window):

       COSTSET=v2 NO_COLD=1 python3 pf_duals.py p30_R0 2006
       COSTSET=v2 NO_COLD=1 TV=dual STOCK=0.95 python3 rolling_horizon.py p30_R0 2006 2
       python3 rolling_summary_r8.py

   `stage6/rolling/run_r8.sh` and `run_r10.sh` run all years and the end-value scalings (`TVSCALE`).

## Which script gives which result

Numbers with an S are in the paper's supplementary material.

| Paper item | Script and settings | Stored result |
|---|---|---|
| Fig. 1 | `stage6/scripts/fig_superstructure.py` | – |
| Fig. S1, Fig. 2 | `stage1/scripts/run_stage1.py`; `stage6/scripts/fig3_colour.py` | `stage1/data/processed` |
| Sections 6.1 and S5.1 (single year) | `stage2/scripts/run_stage2.py`, `stage3/scripts/run_stage3.py` | `stage3/results/real_*` |
| Table 3, Fig. S2, VSS and EVPI | `run_stage4.py --pump 30 --regime R0 --extras`; `stage4/scripts/figs4.py` | `stage4/results_v2/p30_R0_*` |
| Figs 3 and 4 | `stage6/scripts/fig_r10.py` | `stage4/results_v2/p30_R0_*` |
| Table 4 | `run_stage4.py` with `PEN_MULT=0.25` and `4` | `p30_R0_pen*_nocold_*` |
| Table 5, Sections 6.3 and S5.3 | `run_stage4.py` for R0, R1 (`BUY_MULT`) and R2; on/off check with `onoff_check.py` (`TLIM=240 HEUR=0.3`) | `p30_R0`, `p30_R1_b832`, `p30_R1_b813`, `p30_R1_b725`, `p30_R2_nocold`, `onoff/` |
| Table S2 | `run5.py` with `FLEX=0`, `FIXED_LEVEL` | `stage5/results_v2/R0_base`, `R0_fixed20`, `R0_fixed`, `R1_b0.992_*` |
| Table S3 | `run5.py` with `MILL_FEE_MULT`, `MILL_SUPPLY_MULT` | `R0_fee*`, `R0_sup*` |
| Fig. 5 | `run5.py` with `BUY_MULT`, `CAP_MAX`; `stage6/scripts/fig7_r4.py` | `R1_b*_c*` |
| Table 6 | `run_stage4.py --pump 18.5/22/30/37/45`; `onoff_check.py` | `stage4/results_v2/p*_R0_nocold_*`, `onoff/` |
| Fig. 6, Section 6.7 | `run5.py --regime R2`; `onoff_round.py`, `onoff_power.py`; `stage5/scripts/figs5.py` | `R2_*`, `stage5/results_v2/onoff*` |
| Cold room (Sections 6.4 and S5.5) | `run5.py` with `COLD_FORCE`, `COLD_BAND` | `*_cold_pre`, `*_cold_nopre` |
| Table S4 | `run5.py` with `PV_MULT`, `BAT_MULT`, `RATE`, `PUMP_ETA`, `OM_FRAC`, `CONN_MULT` | `R0_sens_*`, `R1_b0.992_conn*`, `R1_sens_adverse` |
| Tables 7 and S5 | `pf_duals.py`, `rolling_horizon.py`, `rolling_summary_r8.py` | `stage6/rolling` |
| Leap day and daily offset (Sections 2.1 and S1.1) | `stage6/scripts/leap_check.py`, `daily_shift_check.py` | printed |

## Data and acknowledgement

The weather data (hourly irradiance, temperature and wind; daily irradiance, temperature, humidity, pressure, wind and corrected precipitation, 2001–2026, in UTC) were obtained from the NASA POWER project for 24.62° N, 88.55° E and are kept unchanged in `stage1/data/raw`. NASA POWER asks users to state the following and to give the service, version and access date:

> The data was obtained from National Aeronautics and Space Administration (NASA) Langley Research Center's Prediction Of Worldwide Energy Resources (POWER) project funded through the NASA Earth Science Division. The data was obtained from the POWER Project's Hourly and Daily data services on 2026/12/16. (The downloaded files do not state a version number.)

The POWER project also asks to be told when its data are passed on to other researchers (larc-power-project@mail.nasa.gov).

Cost and technical parameters, with their sources, are in Table 2 of the paper, Table S1 of its supplementary material, and in `stage2/scripts/params.py` and `stage3/scripts/params3.py`.

## Licence

The code is released under the MIT License (see `LICENSE`). The raw weather files in `stage1/data/raw` are NASA POWER data and are not relicensed; please keep the NASA POWER acknowledgement above.

## Citation

Please cite the paper (details to be added on publication).
