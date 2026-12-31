"""Multi-cut Benders (L-shaped) decomposition for the two-stage stochastic design.
First stage (master MILP): PV, battery energy and power, mill, cold room and grid link sizes plus their build
binaries, for a given pump. Second stage: one full-year 8,760-h operating LP per weather year (pump on/off relaxed),
solved in parallel worker processes that keep their models and warm starts between iterations."""
import time, multiprocessing as mp
import numpy as np, pyomo.environ as pe
from pyomo.contrib.appsi.solvers import Highs
from common4 import year_data, ev_year, capex_terms, capex_value, UB, GRID, MILL, COLD, WATER3
from model4 import build, sub_model, DESIGN
import env5

def _data(key):
    if key == "EV": return ev_year()
    if isinstance(key, str) and key.startswith("EV:"):
        a, b = map(int, key[3:].split("-")); return ev_year(list(range(a, b + 1)))
    return year_data(int(key))

def details(m):
    x = m._x; V = lambda e: float(pe.value(e))
    q = sum(V(x["c"] * (m.Pp[t] - x["p0"] * m.u[t])) for t in m.TI)
    return dict(unmet_prep_m3=sum(V(m.unmet[d]) for d in m.D), short_mm=sum(V(m.short[d]) for d in m.D),
                pumped_m3=q, export_mwh=sum(V(m.exp[t]) for t in m.T) / 1e3, import_mwh=sum(V(m.imp[t]) for t in m.T) / 1e3,
                curt_mwh=sum(V(m.curt[t]) for t in m.T) / 1e3, pv_mwh=V(m.Cpv) * sum(x["g"]) * 0.0 + float(np.sum(x["g"])) * V(m.Cpv) / 1e3,
                milled_t=sum(V(m.M[t]) for t in m.TM), cold_loaded_t=sum(V(m.L[d]) for d in m.D),
                cold_deficit_kwh=sum(V(m.hdef[t]) for t in m.TC) if hasattr(m, 'hdef') else 0.0, revenue_usd=V(x["rev"]), import_cost_usd=V(x["cost_imp"]), demand_charge_usd=V(x["dem"]), dry_mm=sum(V(m.dry[d]) for d in m.D),
                dry_pen_mm=sum(V(m.dry[d]) for d in m.D if x["phase"][d] == "field" and not x["drained"][d]),
                simul_h=int(sum(1 for t in m.T if min(V(m.exp[t]), V(m.imp[t])) > 1e-3)), penalty_usd=V(x["pen"]), water_cost_usd=V(x["wcost"]))

def _worker(conn, keys, pr, regime, relax_u, tlim):
    mods = {}
    for k in keys:
        h, w = _data(k)
        m = sub_model(build(h, w, pr, regime=regime, relax_u=relax_u, relax_z=True))
        s = Highs(); s.config.load_solution = False; s.config.time_limit = tlim
        if not relax_u: s.config.mip_gap = 0.005
        mods[k] = (m, s)
    conn.send("ready")
    while True:
        msg = conn.recv()
        if msg[0] == "stop": break
        cmd, xv, only = msg; out = {}
        for k, (m, s) in mods.items():
            if only is not None and k not in only: continue
            xk = xv["__per"][k] if "__per" in xv else xv
            for d in DESIGN: m.xp[d] = xk[d]
            t0 = time.time(); r = s.solve(m)
            if r.best_feasible_objective is None:
                raise RuntimeError(f"year {k}: {r.termination_condition.name} at {xv}")
            r.solution_loader.load_vars()
            q = float(pe.value(m.oper)); g = {}
            if relax_u:
                du = r.solution_loader.get_duals(cons_to_load=[m.fixx[d] for d in DESIGN]); g = {d: du[m.fixx[d]] for d in DESIGN}
            o = dict(Q=q, grad=g, t=time.time() - t0, status=r.termination_condition.name)
            if not relax_u:
                o["bound"] = r.best_objective_bound
            if cmd == "detail": o["det"] = details(m)
            out[k] = o
        conn.send(out)

class Pool:
    def __init__(self, keys, pr, regime, relax_u=True, nw=4, tlim=600):
        nw = min(nw, len(keys)); self.p = []
        for i in range(nw):
            a, b = mp.Pipe(); pr_ = mp.Process(target=_worker, args=(b, keys[i::nw], pr, regime, relax_u, tlim), daemon=True)
            pr_.start(); self.p.append((pr_, a))
        for _, a in self.p: assert a.recv() == "ready"
    def run(self, x, cmd="eval", only=None):
        """x: one design for every year, or {"__per": {key: design}}; only: restrict to these keys."""
        for _, a in self.p: a.send((cmd, x, None if only is None else set(only)))
        out = {}
        for _, a in self.p: out.update(a.recv())
        return out
    def close(self):
        for p, a in self.p: a.send(("stop",)); p.join(timeout=30)

def master(pr, regime, keys, probs, cuts, fixz=None, fixx=None, center=None, delta=None, thlb=-2e5):
    p0, lin, fix = capex_terms(pr)
    M = pe.ConcreteModel()
    M.x = pe.Var(list(DESIGN), within=pe.NonNegativeReals, bounds=lambda M, k: (0, UB[k]))
    M.z = pe.Var(["zM", "zC", "zG"], within=pe.Binary)
    M.th = pe.Var(range(len(keys)), bounds=(thlb, None))
    if center is not None:          # box trust region around the incumbent (continuous sizes only)
        for k in DESIGN:
            M.x[k].setlb(max(0.0, center[k] - delta[k])); M.x[k].setub(min(UB[k], center[k] + delta[k]))
    M.c1 = pe.Constraint(expr=M.x["CM"] <= UB["CM"] * M.z["zM"])
    M.c2 = pe.Constraint(expr=M.x["CC"] <= UB["CC"] * M.z["zC"])
    M.c3 = pe.Constraint(expr=M.x["CG"] <= UB["CG"] * M.z["zG"])
    if regime == "R0": M.x["CG"].fix(0); M.z["zG"].fix(0)
    if fixz: [M.z[k].fix(v) for k, v in fixz.items()]
    if fixx: [M.x[k].fix(v) for k, v in fixx.items()]
    if env5.COLD_FORCE is not None: M.z["zC"].fix(1); M.x["CC"].fix(env5.COLD_FORCE)
    if env5.CG_MIN is not None and regime != "R0": M.z["zG"].fix(1); M.x["CG"].setlb(env5.CG_MIN)
    M.cuts = pe.ConstraintList()
    for i, xk, qk, gk in cuts:
        M.cuts.add(M.th[i] >= qk + sum(gk[d] * (M.x[d] - xk[d]) for d in DESIGN))
    cap = p0 + sum(lin[k] * M.x[k] for k in lin) + sum(fix[k] * M.z[k] for k in fix)
    M.obj = pe.Objective(expr=cap + sum(probs[i] * M.th[i] for i in range(len(keys))))
    s = Highs(); s.config.mip_gap = 1e-6; s.config.time_limit = 120
    r = s.solve(M)
    return float(pe.value(M.obj)), {d: float(pe.value(M.x[d])) for d in DESIGN}, {k: int(round(pe.value(M.z[k]))) for k in M.z}

DELTA0 = dict(Cpv=40.0, Eb=30.0, Pb=15.0, CM=0.4, CC=40.0, CG=30.0)

def theta_lb(regime):
    """A lower bound on one year's operating cost (= minus the most revenue any design can earn): all offered paddy
    milled, the largest cold room full, the grid link exporting at full rating all year at the higher tariff."""
    rev = sum(MILL["supply"].values()) * (MILL["fee"] - MILL["var_cost"]) + COLD["cap_max"] * COLD["fee_per_t"]
    if regime != "R0": rev += GRID["cap_max"] * 8760 * max(GRID["buyback"], GRID["import_tariff"])
    return -1.05 * rev

def benders(pr, regime, groups, x0s, pool, tol=1e-3, maxit=300, log=print, tag="", wts=None):
    """Multi-cut L-shaped method with a box trust region (Linderoth and Wright 2003 style).
    groups: list of key lists; each group is its own two-stage problem (one group of 25 years = the stochastic
    problem; 25 groups of one year = wait-and-see), iterated together so the yearly LPs share the worker pool.
    x0s: designs used for the first cuts; the best of them is the first trust-region centre. Steps: the master is
    solved inside the box; a serious step (actual drop >= 10% of predicted) moves the centre and doubles the box if
    the step reached its edge; otherwise the box halves after 3 null steps. When the predicted drop inside the box
    is below tol, the master is solved once more without the box to give a valid global lower bound."""
    G = len(groups); thlb = theta_lb(regime)
    probs = wts if wts is not None else [[1.0 / len(g)] * len(g) for g in groups]
    cuts = [[] for _ in groups]; best = [None] * G; done = [False] * G; hist = [[] for _ in groups]
    lbs = [None] * G; delta = [dict(DELTA0) for _ in groups]; nulls = [0] * G; glb = [None] * G
    def evaluate(xs):
        per = {k: xs[gi] for gi, g in enumerate(groups) if xs[gi] is not None for k in g}
        out = pool.run({"__per": per}, only=list(per))
        res = []
        for gi, g in enumerate(groups):
            if xs[gi] is None: res.append(None); continue
            for i, k in enumerate(g): cuts[gi].append((i, dict(xs[gi]), out[k]["Q"], out[k]["grad"]))
            res.append(sum(probs[gi][i] * out[k]["Q"] for i, k in enumerate(g)))
        return res
    for x0 in x0s:
        x0 = {d: min(max(x0.get(d, 0.0), 0.0), UB[d]) for d in DESIGN}
        if regime == "R0": x0["CG"] = 0.0
        if env5.COLD_FORCE is not None: x0["CC"] = env5.COLD_FORCE
        if env5.CG_MIN is not None and regime != "R0": x0["CG"] = max(x0["CG"], env5.CG_MIN)
        z0 = dict(zM=int(x0["CM"] > 1e-6), zC=int(x0["CC"] > 1e-6), zG=int(x0["CG"] > 1e-6))
        eqs = evaluate([x0] * G)
        for gi in range(G):
            ub = capex_value(pr, x0, z0) + eqs[gi]
            if best[gi] is None or ub < best[gi][0]: best[gi] = (ub, x0, z0)
    t0 = time.time()
    for it in range(maxit):
        xs, zs = [None] * G, [None] * G
        for gi in range(G):
            if done[gi]: continue
            lbs[gi], xs[gi], zs[gi] = master(pr, regime, groups[gi], probs[gi], cuts[gi], center=best[gi][1], delta=delta[gi], thlb=thlb)
            pred = best[gi][0] - lbs[gi]
            if pred <= tol * max(abs(best[gi][0]), 1.0):      # no predicted gain inside the box: check globally
                glb[gi], xg, zg = master(pr, regime, groups[gi], probs[gi], cuts[gi], thlb=thlb)
                if best[gi][0] - glb[gi] <= tol * max(abs(best[gi][0]), 1.0):
                    done[gi] = True; xs[gi] = None; continue
                xs[gi], zs[gi], lbs[gi] = xg, zg, glb[gi]; delta[gi] = {k: 2 * v for k, v in delta[gi].items()}
        if all(done): break
        eqs = evaluate(xs)
        for gi in range(G):
            if xs[gi] is None: continue
            ub = capex_value(pr, xs[gi], zs[gi]) + eqs[gi]; pred = best[gi][0] - lbs[gi]
            if ub < best[gi][0] - 0.1 * max(pred, 0):          # serious step
                edge = any(abs(xs[gi][k] - best[gi][1][k]) >= 0.99 * delta[gi][k] for k in DESIGN)
                best[gi] = (ub, xs[gi], zs[gi]); nulls[gi] = 0
                if edge: delta[gi] = {k: min(2 * v, UB[k]) for k, v in delta[gi].items()}
            else:
                nulls[gi] += 1
                if nulls[gi] >= 3: delta[gi] = {k: v / 2 for k, v in delta[gi].items()}; nulls[gi] = 0
            hist[gi].append(dict(it=it, lb_box=lbs[gi], ub=ub, best=best[gi][0], t=time.time() - t0, **xs[gi], **zs[gi]))
        if G == 1 and xs[0] is not None:
            x, z = xs[0], zs[0]
            log(f"  {tag} it {it:3d} box-LB {lbs[0]:10.1f} UB {ub:10.1f} best {best[0][0]:10.1f}  PV {x['Cpv']:.1f} "
                f"Eb {x['Eb']:.1f} Pb {x['Pb']:.1f} CM {x['CM']:.3f} CC {x['CC']:.1f} CG {x['CG']:.1f} z {z} ({time.time()-t0:.0f}s)")
        elif G > 1:
            log(f"  {tag} it {it:3d} groups open {G - sum(done)} ({time.time()-t0:.0f}s)")
    for gi in range(G):
        if glb[gi] is None or not done[gi]:
            glb[gi] = master(pr, regime, groups[gi], probs[gi], cuts[gi], thlb=thlb)[0]
    return [dict(keys=groups[gi], cost=best[gi][0], x=best[gi][1], z=best[gi][2], lb=glb[gi],
                 gap=(best[gi][0] - glb[gi]) / max(abs(best[gi][0]), 1.0), iters=len(hist[gi]), hist=hist[gi],
                 converged=done[gi]) for gi in range(G)]
