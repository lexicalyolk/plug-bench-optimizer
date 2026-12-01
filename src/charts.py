"""Charts for the README.

Usage: python src/charts.py outputs/
"""
import sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

BLUE, ORANGE = "#257de0", "#f47230"          # categorical slots 1-2 (validated palette)
GRAY = "#9c9c9c"                              # de-emphasized baseline
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 11, "text.color": TEXT, "axes.labelcolor": TEXT2,
                     "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.edgecolor": GRID,
                     "font.family": "DejaVu Sans"})


def style(ax, grid_axis="y"):
    ax.grid(axis=grid_axis, color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(length=0)


def title(ax, text):
    ax.set_title(text, loc="left", fontsize=13, color=TEXT, pad=26)


def breakdown_chart(out):
    b = pd.read_csv(f"{out}/peak_breakdown.csv", index_col=0)
    b = b.iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=150)
    ax.barh(b.index, b.benches, color=BLUE, height=0.6)
    for y, (v, pct) in enumerate(zip(b.benches, b.share_pct)):
        ax.text(v + 3, y, f"{v:.0f} benches ({pct:.0f}%)", va="center", fontsize=10, color=TEXT)
    style(ax, "x")
    ax.spines["left"].set_visible(False)
    ax.set_xlim(0, 270)
    ax.set_xlabel("Benches at the peak (57 trays each)")
    total = b.benches.sum()
    ax.set_title(f"What filled the {total:.0f} benches in the peak week (Feb 25, 2013)", loc="left",
                 fontsize=13, color=TEXT, pad=12)
    fig.tight_layout()
    fig.savefig(f"{out}/peak_breakdown.png")


def load_chart(out):
    lo, hi = pd.Timestamp("2012-12-01"), pd.Timestamp("2013-05-20")
    series = [("Today", "weekly_load_separate.csv", GRAY),
              ("Combine partial trays", "weekly_load_combined.csv", ORANGE),
              ("Combine + shift 10 internal lots ±1 week", "weekly_load_plan_10.csv", BLUE)]
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=150)
    for label, f, color in series:
        d = pd.read_csv(f"{out}/{f}", parse_dates=["week"])
        d = d[d.week.between(lo, hi)]
        ax.plot(d.week, d.benches, color=color, lw=2, solid_capstyle="round",
                label=f"{label} (peak {d.benches.max():.0f})")
    style(ax)
    ax.set_ylabel("Benches in use (57 trays each)")
    ax.set_ylim(0, 420)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    title(ax, "Weekly plug bench use, 2012-13, no customer orders moved")
    ax.legend(loc="upper left", bbox_to_anchor=(0, 1.1), ncol=2, frameon=False, fontsize=9.5)
    fig.tight_layout()
    fig.savefig(f"{out}/bench_load_before_after.png")


def tradeoff_chart(out):
    c = pd.read_csv(f"{out}/internal_tradeoff.csv")
    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=150)
    ax.plot(c.internal_lots_moved, c.peak_benches, color=BLUE, lw=2, marker="o", markersize=7,
            markeredgecolor="white", markeredgewidth=2)
    for _, r in c[c.internal_lots_allowed.isin([0, 5, 10, 47])].iterrows():
        ax.annotate(f"{r.peak_benches:.0f}", (r.internal_lots_moved, r.peak_benches), xytext=(0, 9),
                    textcoords="offset points", ha="center", fontsize=10, color=TEXT)
    style(ax)
    ax.set_xlabel("Internal plug lots shifted by one week (of 215)")
    ax.set_ylabel("Peak benches (partials combined)")
    ax.set_ylim(320, 370)
    ax.set_title("Peak benches vs. internal lots moved", loc="left", fontsize=13, color=TEXT, pad=12)
    fig.tight_layout()
    fig.savefig(f"{out}/internal_tradeoff.png")


def run_size_chart(out):
    t = pd.read_csv(f"{out}/run_size_analysis.csv")
    x = np.arange(len(t))
    w = 0.38
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=150)
    ax.bar(x - w / 2 - 0.01, t.pct_line_time, w, color=BLUE, label="Share of sow-line time")
    ax.bar(x + w / 2 + 0.01, t.pct_trays, w, color=ORANGE, label="Share of trays sown")
    for xi, v in zip(x, t.pct_line_time):
        ax.text(xi - w / 2, v + 0.6, f"{v:.0f}%", ha="center", fontsize=9, color=TEXT)
    for xi, v in zip(x, t.pct_trays):
        ax.text(xi + w / 2, v + 0.6, f"{v:.0f}%", ha="center", fontsize=9, color=TEXT)
    style(ax)
    ax.set_xticks(x, [f"{r} tray{'s' if r != '1' else ''}" for r in t.run_size])
    ax.set_xlabel("Run size (one variety and tray size in one sow week, rounded up to whole trays)")
    ax.set_ylabel("Percent of season total")
    ax.set_ylim(0, 36)
    small = t[t.run_size.isin(["1", "2"])]
    title(ax, f"Runs of 1-2 trays: {small.pct_line_time.sum():.0f}% of sow-line time, "
              f"{small.pct_trays.sum():.0f}% of trays")
    ax.legend(loc="upper left", bbox_to_anchor=(0, 1.1), ncol=2, frameon=False, fontsize=10)
    fig.tight_layout()
    fig.savefig(f"{out}/run_size_labor.png")


if __name__ == "__main__":
    out = sys.argv[1].rstrip("/")
    breakdown_chart(out)
    load_chart(out)
    tradeoff_chart(out)
    run_size_chart(out)
    print("charts written")
