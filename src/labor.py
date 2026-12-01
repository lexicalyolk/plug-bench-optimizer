"""Sow-line labor model on the full sow schedule.

Each sow week, the line sows every (variety, tray size) combination as one run, overstart
included, grouped by tray size:
  seed-only changeovers  = runs - tray sizes      (3 min each)
  tray-size changeovers  = tray sizes - 1         (6 min each)
  run time               = trays / 180 per hour
Line hours x 3-person crew = labor hours.

Usage: python src/labor.py data/processed/sow_lines.csv outputs/
"""
import sys
import numpy as np
import pandas as pd

SEED_CHANGE_MIN = 3
SIZE_CHANGE_MIN = 6
TRAYS_PER_HOUR = 180
CREW = 3
REGULAR_HOURS = 40


def runs_table(lines):
    return lines.groupby(["sow_date", "tray_size", "variety"], as_index=False).agg(
        trays=("sow_trays", "sum"), sources=("source", lambda s: ",".join(sorted(set(s)))))


def weekly_sowing(lines):
    runs = runs_table(lines)
    w = runs.groupby("sow_date").agg(runs=("variety", "size"), tray_sizes=("tray_size", "nunique"),
                                     trays=("trays", "sum")).reset_index()
    w["seed_changes"] = w["runs"] - w["tray_sizes"]
    w["size_changes"] = w["tray_sizes"] - 1
    w["changeover_hours"] = (w["seed_changes"] * SEED_CHANGE_MIN + w["size_changes"] * SIZE_CHANGE_MIN) / 60
    w["run_hours"] = w["trays"] / TRAYS_PER_HOUR
    w["line_hours"] = w["changeover_hours"] + w["run_hours"]
    w["crew_hours"] = w["line_hours"] * CREW
    w["overtime_crew_hours"] = (w["line_hours"] - REGULAR_HOURS).clip(lower=0) * CREW
    return w


def run_size_analysis(lines):
    runs = runs_table(lines)
    bins = [0, 1, 2, 4, 9, 19, np.inf]
    labels = ["1", "2", "3-4", "5-9", "10-19", "20+"]
    # sow amounts include quarter trays; a run of 1.25 trays counts in the "2" bucket
    runs["run_size"] = pd.cut(np.ceil(runs["trays"] - 1e-9), bins=bins, labels=labels)
    runs["line_min"] = SEED_CHANGE_MIN + runs["trays"] / TRAYS_PER_HOUR * 60
    t = runs.groupby("run_size", observed=True).agg(runs=("trays", "size"), trays=("trays", "sum"),
                                                     line_min=("line_min", "sum")).reset_index()
    t["pct_runs"] = t["runs"] / t["runs"].sum() * 100
    t["pct_trays"] = t["trays"] / t["trays"].sum() * 100
    t["pct_line_time"] = t["line_min"] / t["line_min"].sum() * 100
    t["line_min_per_tray"] = t["line_min"] / t["trays"]
    return t


def line_min_per_tray(run_trays):
    return (SEED_CHANGE_MIN + run_trays / TRAYS_PER_HOUR * 60) / run_trays


if __name__ == "__main__":
    lines = pd.read_csv(sys.argv[1], parse_dates=["sow_date", "ship_date"])
    out = sys.argv[2].rstrip("/")
    w = weekly_sowing(lines)
    w.to_csv(f"{out}/weekly_sowing.csv", index=False, date_format="%Y-%m-%d")
    tot = w[["runs", "trays", "changeover_hours", "run_hours", "line_hours", "crew_hours", "overtime_crew_hours"]].sum()
    print(tot.round(1).to_string())
    print(f"changeover share of line time: {tot.changeover_hours / tot.line_hours * 100:.1f}%")
    top = w.sort_values("line_hours", ascending=False).head(5)
    print("busiest weeks:\n", top[["sow_date", "runs", "trays", "line_hours", "overtime_crew_hours"]].round(1).to_string(index=False))
    rs = run_size_analysis(lines)
    rs.to_csv(f"{out}/run_size_analysis.csv", index=False)
    print(rs.round(1).to_string(index=False))
    print(f"line min/tray: 1-tray run {line_min_per_tray(1):.2f}, 20-tray run {line_min_per_tray(20):.2f} "
          f"-> {line_min_per_tray(1) / line_min_per_tray(20):.1f}x")
    v = lines.groupby("variety")["sow_trays"].sum()
    small = v[v <= 10]
    print(f"varieties: {len(v)}; sown <=10 trays all season: {len(small)} ({len(small)/len(v)*100:.0f}%), "
          f"{small.sum()/v.sum()*100:.1f}% of trays")
    by_src = runs_table(lines).assign(single=lambda r: r.trays <= 1.0001)
    print("runs by source mix:", by_src.groupby("sources").agg(runs=("trays", "size"), trays=("trays", "sum")).round(0).to_dict("index"))
