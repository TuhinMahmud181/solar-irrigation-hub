"""Short check (about two minutes): re-evaluates the stored no-grid and paid-export designs (pump relaxed) on all
25 weather years, compares each year's operating cost with the stored results in stage4/results_v2, and prints
the expected annual cost (paper, Section 6.3: 14,019 USD/yr without a grid, 4,790 USD/yr with paid export; 5,128 USD/yr with paid export at the assumed 8.13 BDT/kWh).
Run from the repository root:  COSTSET=v2 python3 checks/quick_check.py"""
import os, sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("COSTSET", "v2")
sys.path.insert(0, str(ROOT / "stage4" / "scripts"))
import pandas as pd
YEARS = list(range(2001, 2026))
CASES = [("p30_R0", "R0", {}), ("p30_R1_b832", "R1", {"BUY_MULT": "0.991955"}), ("p30_R1_b813", "R1", {"BUY_MULT": "0.969491"})]
def main():
    tag, regime = sys.argv[1], sys.argv[2]
    from bend4 import Pool
    from common4 import capex_value
    res = ROOT / "stage4" / "results_v2"
    x = json.load(open(res / f"{tag}_summary.json"))["designs"]["RP"]["design"]
    stored = pd.read_csv(res / f"{tag}_years_RP.csv", index_col="year")
    s = json.load(open(res / f"{tag}_summary.json"))["designs"]["RP"]
    pool = Pool(YEARS, 30, regime, nw=4); out = pool.run(x, "eval", only=YEARS); pool.close()
    worst = 0.0
    for y in YEARS:
        new, old = out[y]["Q"], stored.loc[y, "oper_usd"]; worst = max(worst, abs(new - old))
    exp = float(stored.capex_ann_usd.iloc[0]) + sum(out[y]["Q"] for y in YEARS) / len(YEARS)
    print(f"{tag}: expected annual cost {exp:,.0f} USD/yr; design PV {x['Cpv']:.0f} kWp, battery {x['Eb']:.0f} kWh, link {x['CG']:.0f} kW")
    print(f"{tag}: largest yearly difference {worst:.2f} USD -> {'OK' if worst < 5 else 'CHECK'}")
if __name__ == "__main__":
    if len(sys.argv) == 1:
        import subprocess
        for tag, reg, env in CASES:
            subprocess.run([sys.executable, __file__, tag, reg], env={**os.environ, **env}, check=True)
    else:
        main()
