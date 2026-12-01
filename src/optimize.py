"""Bench-peak optimization on the full sow schedule.

Levers, from least to most disruptive:
  1. Combine partial trays (same sow week, ship week, tray size and crop) - no scheduling change.
  2. Shift internal plug lots by up to +/-1 week (sowing and move-out shift together).
  3. Move customer shipments by +/-1 week - only within an explicit budget (default 0).

Mixed-integer program (SciPy / HiGHS):
  x[l,k] = 1 if lot l takes shift k.   min peak P
  s.t.  one shift per lot
        weekly bench trays <= P
        weekly sow-line hours <= today's busiest week   (no new labor crunch)
        customer lots moved <= budget
Then a second solve keeps that peak and moves as few lots as possible.

Usage: python src/optimize.py data/processed/sow_lines.csv outputs/
"""
import os
import sys
import numpy as np
import pandas as pd
from scipy.optimize import milp, LinearConstraint, Bounds
from scipy.sparse import lil_matrix, csr_matrix, hstack

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from load import read_lines, weekly_load, physical_trays, TRAYS_PER_BENCH, EPS

SEED_CHANGE_MIN = 3
TRAYS_PER_HOUR = 180


class PeakModel:
    def __init__(self, lines, combine=True, customer_shift=1, internal_shift=1):
        self.df = lines.reset_index(drop=True).copy()
        # bench trays per line: exact fill if partials are combined, whole trays if not
        self.df["bench_trays"] = self.df["sow_trays"] if combine else np.ceil(self.df["sow_trays"] - EPS)
        # sow-line minutes per line: one seed change + run time (an upper-bound proxy)
        self.df["line_min"] = SEED_CHANGE_MIN + self.df["sow_trays"] / TRAYS_PER_HOUR * 60
        self.combine = combine
        allowed = {"internal": range(-internal_shift, internal_shift + 1),
                   "customer": range(-customer_shift, customer_shift + 1),
                   "other": range(0, 1)}
        lots = self.df.groupby("lot_id")["source"].first()
        self.vars = [(lot, k) for lot, src in lots.items() for k in allowed[src]]
        self.vidx = {v: i for i, v in enumerate(self.vars)}
        self.lots = lots
        start = self.df["sow_date"].min() - pd.Timedelta(weeks=max(customer_shift, internal_shift))
        self.start = start
        sw = ((self.df["sow_date"] - start).dt.days // 7).to_numpy()
        hw = ((self.df["ship_date"] - start).dt.days // 7).to_numpy()
        self.n_weeks = int(hw.max()) + max(customer_shift, internal_shift) + 1
        n = len(self.vars)
        B = lil_matrix((self.n_weeks, n))
        S = lil_matrix((self.n_weeks, n))
        for lot, s, h, bt, lm in zip(self.df["lot_id"], sw, hw, self.df["bench_trays"], self.df["line_min"]):
            for k in allowed[lots[lot]]:
                j = self.vidx[(lot, k)]
                for w in range(s + k, h + k):
                    B[w, j] += bt
                S[s + k, j] += lm / 60
        self.B, self.S = csr_matrix(B), csr_matrix(S)
        A = lil_matrix((len(lots), n))
        lot_row = {lot: i for i, lot in enumerate(lots.index)}
        for j, (lot, k) in enumerate(self.vars):
            A[lot_row[lot], j] = 1
        self.A = csr_matrix(A)
        self.is_move = np.array([k != 0 for _, k in self.vars], float)
        self.is_cust_move = np.array([(k != 0) and lots[lot] == "customer" for lot, k in self.vars], float)
        self.is_int_move = np.array([(k != 0) and lots[lot] == "internal" for lot, k in self.vars], float)
        base = np.array([k == 0 for _, k in self.vars], float)
        self.base_hours_cap = float((self.S @ base).max())

    def _solve(self, c_x, c_p, extra, peak_ub=None, time_limit=300):
        n = len(self.vars)
        N = n + 1
        Bp = hstack([self.B, csr_matrix(-np.ones((self.n_weeks, 1)))]).tocsr()
        cons = [LinearConstraint(hstack([self.A, csr_matrix((self.A.shape[0], 1))]).tocsr(), 1, 1),
                LinearConstraint(Bp, -np.inf, 0),
                LinearConstraint(hstack([self.S, csr_matrix((self.n_weeks, 1))]).tocsr(), -np.inf, self.base_hours_cap)]
        cons += extra
        ub = np.r_[np.ones(n), np.inf if peak_ub is None else peak_ub]
        res = milp(np.r_[c_x, c_p], constraints=cons, integrality=np.r_[np.ones(n), 0],
                   bounds=Bounds(np.zeros(N), ub), options={"time_limit": time_limit, "mip_rel_gap": 1e-4})
        return res

    def solve(self, customer_budget=0, internal_budget=None):
        n = len(self.vars)
        budget = [LinearConstraint(csr_matrix(np.r_[self.is_cust_move, 0].reshape(1, -1)), 0, customer_budget)]
        if internal_budget is not None:
            budget.append(LinearConstraint(csr_matrix(np.r_[self.is_int_move, 0].reshape(1, -1)), 0, internal_budget))
        r1 = self._solve(np.zeros(n), 1.0, budget)
        peak = r1.x[-1]
        # stage 2: same peak (tiny tolerance), fewest lots moved; customer moves weigh more
        r2 = self._solve(self.is_move + 10 * self.is_cust_move, 0.0, budget, peak_ub=peak + 0.5)
        res = r2 if r2.x is not None else r1
        x = np.round(res.x[:n])
        shift = {lot: k for (lot, k), v in zip(self.vars, x) if v > 0.5}
        return shift, {"stage1_status": r1.status, "stage2_status": res.status, "lp_peak": peak}


def evaluate(lines, shift, combine):
    per_line = lines["lot_id"].map(shift).fillna(0).astype(int).to_numpy()
    mode = "combined" if combine else "separate"
    load = weekly_load(lines, mode, per_line)
    moved = {l: k for l, k in shift.items() if k != 0}
    src = lines.groupby("lot_id")["source"].first()
    d = lines.assign(shift=per_line)
    d["sow_date"] = d["sow_date"] + pd.to_timedelta(d["shift"] * 7, unit="D")
    hours = (d.groupby("sow_date").apply(lambda g: (SEED_CHANGE_MIN * len(g) + g.sow_trays.sum() / TRAYS_PER_HOUR * 60) / 60,
                                         include_groups=False))
    return {"peak_trays": load.trays_on_bench.max(), "peak_benches": load.benches.max(),
            "internal_lots_moved": sum(1 for l in moved if src[l] == "internal"),
            "customer_lots_moved": sum(1 for l in moved if src[l] == "customer"),
            "internal_trays_moved": float(d.loc[(d["shift"] != 0) & (d.source == "internal"), "sow_trays"].sum()),
            "customer_trays_moved": float(d.loc[(d["shift"] != 0) & (d.source == "customer"), "sow_trays"].sum()),
            "max_week_line_hours_proxy": float(hours.max()), "load": load, "shift_per_line": per_line}


if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2].rstrip("/")
    lines = read_lines(src)
    rows = []

    def record(name, combine, shift, info=None):
        r = evaluate(lines, shift, combine)
        rows.append({"scenario": name, "combine_partials": combine,
                     **{k: v for k, v in r.items() if k not in ("load", "shift_per_line")},
                     "solver": "" if info is None else f"{info['stage1_status']}/{info['stage2_status']}"})
        print(f"{name:55s} peak {r['peak_benches']:6.1f} benches | internal lots moved {r['internal_lots_moved']:3d} "
              f"| customer lots moved {r['customer_lots_moved']:3d} | max wk line-hrs {r['max_week_line_hours_proxy']:.1f}")
        return r

    record("Today: no changes", False, {})
    record("1. Combine partial trays", True, {})
    m_sep = PeakModel(lines, combine=False, customer_shift=1)
    s, info = m_sep.solve(customer_budget=0)
    record("2. Shift internal plugs ±1 wk (no combining)", False, s, info)
    m = PeakModel(lines, combine=True, customer_shift=1)
    print(f"(sow-line hours cap = today's busiest week: {m.base_hours_cap:.1f} line-hours, proxy)")
    best = None
    for budget in (0, 5, 10, 20, 40):
        s, info = m.solve(customer_budget=budget)
        name = "1+2. Combine + shift internal" if budget == 0 else f"1+2+3. ...plus up to {budget} customer moves"
        r = record(name, True, s, info)
        if budget == 0:
            best = (s, r)
            plan = lines.assign(shift_weeks=r["shift_per_line"])
            moves = (plan[plan.shift_weeks != 0]
                     .groupby(["lot_id", "source", "crop", "sow_date", "ship_date", "shift_weeks"], as_index=False)
                     .agg(trays=("sow_trays", "sum"), varieties=("variety", "nunique")))
            moves["new_sow_date"] = moves["sow_date"] + pd.to_timedelta(moves["shift_weeks"] * 7, unit="D")
            moves["new_ship_date"] = moves["ship_date"] + pd.to_timedelta(moves["shift_weeks"] * 7, unit="D")
            moves.sort_values("sow_date").to_csv(f"{out}/plan_47_internal_moves.csv", index=False, date_format="%Y-%m-%d")
            r["load"].to_csv(f"{out}/weekly_load_plan_47.csv", index=False, date_format="%Y-%m-%d")
    pd.DataFrame(rows).to_csv(f"{out}/scenarios.csv", index=False)

    # Trade-off: peak vs number of internal lots moved (partials combined, no customer moves)
    curve = []
    for ib in (0, 5, 10, 15, 20, 30, 40, 47):
        s, info = m.solve(customer_budget=0, internal_budget=ib)
        r = evaluate(lines, s, True)
        curve.append({"internal_lots_allowed": ib, "internal_lots_moved": r["internal_lots_moved"],
                      "internal_trays_moved": r["internal_trays_moved"], "peak_benches": r["peak_benches"],
                      "solver": f"{info['stage1_status']}/{info['stage2_status']}"})
        print(f"  internal budget {ib:2d}: peak {r['peak_benches']:.1f} benches, moved {r['internal_lots_moved']}")
        if ib == 10:   # practical recommended plan
            plan = lines.assign(shift_weeks=r["shift_per_line"])
            mv = (plan[plan.shift_weeks != 0]
                  .groupby(["lot_id", "crop", "sow_date", "ship_date", "shift_weeks"], as_index=False)
                  .agg(trays=("sow_trays", "sum"), varieties=("variety", "nunique")))
            mv["new_sow_date"] = mv["sow_date"] + pd.to_timedelta(mv["shift_weeks"] * 7, unit="D")
            mv["new_ship_date"] = mv["ship_date"] + pd.to_timedelta(mv["shift_weeks"] * 7, unit="D")
            mv.sort_values("sow_date").to_csv(f"{out}/plan_10_internal_moves.csv", index=False, date_format="%Y-%m-%d")
            r["load"].to_csv(f"{out}/weekly_load_plan_10.csv", index=False, date_format="%Y-%m-%d")
    pd.DataFrame(curve).to_csv(f"{out}/internal_tradeoff.csv", index=False)
