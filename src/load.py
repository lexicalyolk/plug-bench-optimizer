"""Weekly bench load from the sow schedule.

A tray occupies bench space from its sow week up to (not including) its ship week.
Physical trays: each order line is sown as whole trays plus, usually, one partly filled tray
(the overstart). Two ways to count:
  separate  - every line's partial tray is its own tray (current practice)
  combined  - partial trays that share sow week, ship week, tray size and crop go into shared trays
"""
import numpy as np
import pandas as pd

TRAYS_PER_BENCH = 57
EPS = 1e-9


def read_lines(path):
    return pd.read_csv(path, parse_dates=["sow_date", "ship_date"])


def shifted(df, shift_weeks=None):
    d = df.copy()
    if shift_weeks is not None:
        delta = pd.to_timedelta(np.asarray(shift_weeks) * 7, unit="D")
        d["sow_date"] = d["sow_date"] + delta
        d["ship_date"] = d["ship_date"] + delta
    return d


def physical_trays(df, mode="separate"):
    """Rows of (sow_date, ship_date, trays) counting physical trays."""
    d = df.copy()
    if mode == "separate":
        d["trays"] = np.ceil(d["sow_trays"] - EPS)
        return d[["sow_date", "ship_date", "trays"]]
    if mode == "exact":
        d["trays"] = d["sow_trays"]
        return d[["sow_date", "ship_date", "trays"]]
    if mode == "combined":
        d["full"] = np.floor(d["sow_trays"] + EPS)
        d["part"] = (d["sow_trays"] - d["full"]).clip(lower=0)
        g = d.groupby(["sow_date", "ship_date", "tray_size", "crop"], as_index=False).agg(
            full=("full", "sum"), part=("part", "sum"))
        g["trays"] = g["full"] + np.ceil(g["part"] - EPS)
        return g[["sow_date", "ship_date", "trays"]]
    raise ValueError(mode)


def weekly_load(df, mode="separate", shift_weeks=None, start=None, end=None):
    d = physical_trays(shifted(df, shift_weeks), mode)
    start = start or d["sow_date"].min() - pd.Timedelta(weeks=2)
    end = end or d["ship_date"].max() + pd.Timedelta(weeks=2)
    weeks = pd.date_range(start, end, freq="7D")
    sow = d["sow_date"].to_numpy()
    ship = d["ship_date"].to_numpy()
    t = d["trays"].to_numpy()
    on = np.array([t[(sow <= w) & (ship > w)].sum() for w in weeks.to_numpy()])
    return pd.DataFrame({"week": weeks, "trays_on_bench": on, "benches": on / TRAYS_PER_BENCH})


def peak_breakdown(df, week):
    """What occupies the benches in one week (current practice: separate partial trays)."""
    on = df[(df["sow_date"] <= week) & (df["ship_date"] > week)].copy()
    on["empty_cells"] = np.ceil(on["sow_trays"] - EPS) - on["sow_trays"]
    # base trays = sown minus overstart, so the parts add up to trays sown exactly
    on["ordered_trays"] = (on["sow_trays"] - on["overstart_trays"]).clip(lower=0)
    on["overstart_trays"] = on["sow_trays"] - on["ordered_trays"]
    rows = {
        "Customer orders": on.loc[on.source == "customer", "ordered_trays"].sum(),
        "Internal plugs": on.loc[on.source == "internal", "ordered_trays"].sum(),
        "Other (patchers, tests, unclear)": on.loc[on.source == "other", "ordered_trays"].sum(),
        "Overstart": on["overstart_trays"].sum(),
        "Empty cells in partial trays": on["empty_cells"].sum(),
    }
    b = pd.Series(rows).rename("trays").to_frame()
    b["benches"] = b["trays"] / TRAYS_PER_BENCH
    b["share_pct"] = b["trays"] / b["trays"].sum() * 100
    return b


if __name__ == "__main__":
    import sys
    lines = read_lines(sys.argv[1])
    out = sys.argv[2].rstrip("/")
    for mode in ("separate", "combined", "exact"):
        L = weekly_load(lines, mode)
        L.to_csv(f"{out}/weekly_load_{mode}.csv", index=False, date_format="%Y-%m-%d")
        pk = L.loc[L.trays_on_bench.idxmax()]
        tot = physical_trays(lines, mode)["trays"].sum()
        print(f"{mode:9s}: season trays {tot:,.0f} | peak {pk.trays_on_bench:,.0f} trays = {pk.benches:.1f} benches, week of {pk.week.date()}")
    sep = weekly_load(lines, "separate")
    wk = sep.loc[sep.trays_on_bench.idxmax(), "week"]
    b = peak_breakdown(lines, wk)
    b.to_csv(f"{out}/peak_breakdown.csv")
    print(b.round(1).to_string())
    print("sum check:", round(b.trays.sum()), "vs", round(sep.trays_on_bench.max()))
