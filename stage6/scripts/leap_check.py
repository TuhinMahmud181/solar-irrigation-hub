"""effect of removing 29 February. For a fixed design, each leap year (2004-2024) is operated twice with
perfect foresight (pump relaxed): with 29 February removed (as in the main results, 365 days) and with it kept
(366 days, actual calendar). Usage: COSTSET=v2 NO_COLD=1 [BUY_MULT=..] python3 leap_check.py TAG"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "stage4" / "scripts"))
import pyomo.environ as pe
from pyomo.contrib.appsi.solvers import Highs
import common4
from common4 import year_data
from model4 import build, sub_model, DESIGN
from bend4 import details
tag = sys.argv[1]
S = json.load(open(ROOT / "stage4" / "results_v2" / f"{tag}_summary.json")); x = S["designs"]["RP"]["design"]
def run(h, w):
    m = sub_model(build(h, w, S["pump_kw"], regime=S["regime"], relax_u=True, relax_z=True))
    for k in DESIGN: m.xp[k] = x[k]
    s = Highs(); s.config.load_solution = False; r = s.solve(m); r.solution_loader.load_vars()
    return dict(oper=float(pe.value(m.oper)), **details(m))
out = {}
for y in (2004, 2008, 2012, 2016, 2020, 2024):
    H, W = common4._raw()
    hk = H[H.index.year == y]; wk = W[W.index.year == y]
    assert len(hk) == 8784 and len(wk) == 366
    a = run(*year_data(y)); b = run(hk, wk)
    out[y] = dict(dropped=a, kept=b)
    print(f"{tag} {y}: oper {a['oper']:.0f} -> {b['oper']:.0f} ({b['oper']-a['oper']:+.0f}) | unmet {a['unmet_prep_m3']:.0f} -> {b['unmet_prep_m3']:.0f} | "
          f"pumped {a['pumped_m3']:.0f} -> {b['pumped_m3']:.0f} | pv {a['pv_mwh']:.1f} -> {b['pv_mwh']:.1f} | export {a['export_mwh']:.1f} -> {b['export_mwh']:.1f} | milled {a['milled_t']:.0f} -> {b['milled_t']:.0f}", flush=True)
json.dump(out, open(ROOT / "stage6" / "rolling" / "r8" / f"leap_{tag}.json", "w"), indent=1, default=float)
