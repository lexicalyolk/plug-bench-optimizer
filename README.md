# Plug Bench Capacity Optimizer


This project uses a full season of plug production from a wholesale greenhouse: every tray sown for customers, for the greenhouse's own finished crops, and as overstart. It measures what fills the benches at the peak, then uses mixed-integer optimization to test three ways to free space, from least to most disruptive:

1. **Combine partial trays:** sow the leftover partial overstart trays of several varieties into shared trays.
2. **Shift internal plugs by up to one week:** 
3. **Move customer shipments by one week:** a last resort, measured separately.

## Results

**Without moving any customer order, combining partial trays and shifting 10 internal plug lots by one week cuts the peak from 378 to 343 benches (−9%). Shifting 47 internal lots reaches 334 (−12%).** Neither plan adds sow-line overtime.

![Weekly bench use](outputs/bench_load_before_after.png)

### What fills the benches at the peak

![Peak breakdown](outputs/peak_breakdown.png)

Customer orders are only 59% of peak bench space. The greenhouse's own plugs take 23%, overstart 11%, and the empty cells in partially filled trays another 5%.

### Lever 1: combine partial trays

Each order line is sown as the order plus overstart, often in quarter-tray steps (1.25 trays, 2.5 trays). In practice, each line's leftover partial tray got its own tray. In the 2012–13 season:

- **Partial trays:** 3,149 of 6,514 sown lines (48%) ended in one, on average 43% full.
- **Combining them** (same sow week, ship week, tray size and crop) saves **1,591 trays a season** (35,949 → 34,358), along with the growing media and tray handling.
- **Peak benches:** 378 → 363 (−15 benches, −4%), with no change to any schedule.
- **No extra changeovers:** each variety's partial is sown during that variety's normal run, so the shared tray just passes through the seeder again.

### Lever 2: shift internal plugs by up to one week

The greenhouse's own plugs were about 10,400 trays a season, almost a third of all plug production, in 215 lots (one crop, sown and moved out in the same weeks). The model shifts a lot's sowing and move-out together by one week at most.

![Internal trade-off](outputs/internal_tradeoff.png)

| Internal lots shifted | Trays shifted | Peak benches (partials combined) |
|---|---|---|
| 0 | 0 | 363 |
| 5 | 1,139 | 348 |
| **10** | **1,563** | **343** |
| 20 | 2,116 | 338 |
| 47 (no further gain past this) | 2,631 | 334 |

The first five lots do most of the work. In the 10-lot plan, four lots that would leave the plug house just after the peak move out a week earlier, and six that would be sown in the peak week are sown a week later (`outputs/plan_10_internal_moves.csv`).

### Lever 3, last resort: customer shipments

| Scenario | Peak benches | Change vs. today |
|---|---|---|
| Today | 378 | — |
| 1. Combine partial trays | 363 | −4% |
| 2. Shift internal plugs only (no combining) | 349 | −8% |
| 1 + 2 | 334 | −12% |
| 1 + 2 + up to 5 customer moves | 312 | −17% |
| 1 + 2 + up to 10 customer moves | 305 | −19% |
| 1 + 2 + up to 20 customer moves | 295 | −22% |
| 1 + 2 + up to 40 customer moves | 283 | −25% |

Customer moves can roughly double the reduction, but every one is a conversation with a customer. The greenhouse controls the first two levers itself.

## Sow-line labor: what drives it

Sowing time depends less on tray count than on how often the seeder changes over. A new variety means a seed change, and a new tray size means changing trays and setup.

**Labor model, per sow week:** line hours = seed changes × 3 min + tray-size changes × 6 min + trays ÷ 180 per hour, with a 3-person crew and a 40-hour regular week.

- **Changeovers were 61% of sow-line time:** 297 of 487 line-hours, about 890 crew-hours over the season.
- **The busiest weeks**, late January to mid-February, ran slightly over 40 line-hours, about 15 crew-hours of overtime for the season.
- **The bench plans don't add sowing overtime.** In the 10-lot plan the busiest week drops from 42.5 to 41.9 line-hours and overtime is unchanged. The 47-lot plan cuts overtime to 9 crew-hours.

![Run size vs. sow-line time](outputs/run_size_labor.png)

- **Runs of 1–2 trays** (one variety and tray size in one sow week) were 36% of all runs and a quarter of sow-line time, but under 9% of trays sown.
- **Cost per tray:** a single-tray run costs about 3.3 line-minutes per tray. A 20-tray run costs about 0.5, so small runs take roughly **7 times more labor per tray**.
- **Small varieties:** 725 of 1,336 varieties (54%) were sown at 10 trays or fewer all season, together 8% of volume.

**Implication:** the labor fix is commercial, not scheduling. Options include minimum quantities per variety, a small-run surcharge priced to the changeover cost, or trimming slow varieties from the catalog. It's the same SKU-complexity trade-off consumer goods companies face: variety wins orders, but every extra variety adds setup cost.

## The model

**Data:** 6,514 sown lines and 34,158 trays from the 2012–13 sow schedule: customer orders from about 115 customers, internal plugs, overstart and a few hundred trays of patchers and germination tests. Each line has a sow week, a ship or move-out week, a tray size, a variety and trays sown.

**Lots** are the units that can move: a customer order shipping in one week (410 lots), or one crop's internal plugs sown and moved out in the same weeks (215 lots). Everything else stays fixed.

**Decision variables:** $x_{l,k} \in \{0,1\}$, equal to 1 if lot $l$ shifts by $k$ weeks. Internal lots can take $k \in \{-1, 0, +1\}$. Customer lots can too, but only within a move budget $M$ (0 unless stated).

**Model:**

$$\min P \quad \text{s.t.} \quad \sum_k x_{l,k} = 1 \;\; \forall l, \qquad \sum_{l,k} b_{w,l,k}\, x_{l,k} \le P \;\; \forall w, \qquad \sum_{l,k} h_{w,l,k}\, x_{l,k} \le H \;\; \forall w, \qquad \sum_{l \in \text{cust},\, k \ne 0} x_{l,k} \le M$$

Here $b_{w,l,k}$ is the trays lot $l$ puts on benches in week $w$ under shift $k$, from sow week up to ship week. $h_{w,l,k}$ is its sow-line hours in week $w$, approximated as one seed change per line plus run time. $H$ is today's busiest week by the same measure, so no plan creates a busier sowing week. A second solve keeps the optimal peak and moves as few lots as possible, with customer moves weighted 10 times heavier than internal ones. In the trade-off curve, a further constraint caps internal moves.

**Partial trays:** with combining, bench trays are counted at exact fill in the optimization. Reported peaks are then recounted with real tray packing (whole trays per line, plus partials pooled by sow week, ship week, tray size and crop). Without combining, each line counts as whole trays, rounded up.

Solved with SciPy's `milp` (HiGHS) to within 0.01% of optimal. Each scenario takes seconds.

## Data cleaning

The source is a working Excel order book with 51 tabs. `src/clean.py` reads the sow schedule and:
- parses week labels like "[5] 1/28" into dates (the season runs August 2012 to July 2013) and drops 4 unusable lines: three germination tests with no ship week and one zero-tray line
- classifies each line as customer, internal (the greenhouse's own plugs) or other (patchers, germination tests and a few unclear entries, held fixed)
- fixes spreadsheet auto-fill typos in tray sizes (513–522 should be 512), fills 55 blank tray sizes from the same variety elsewhere in the schedule, and labels lines with no variety as "<crop> (unspecified)"
- **replaces customer names with codes** (C001, C002, …) and labels the greenhouse's own plugs INTERNAL

The raw workbook is not included in this repo. `data/processed/sow_lines.csv` contains the cleaned, anonymized lines.

## Assumptions and limitations

- **Capacity unit:** 57 trays per bench. All plug tray sizes (144, 288 and 512 cells) use the same footprint.
- **Bench time:** plugs occupy a bench from the sow week to the ship or move-out week. Germination chamber time isn't modeled separately.
- **Combining partials** assumes varieties of the same crop, tray size and timing can share a tray, which matches their growing conditions.
- **Internal flexibility** is capped at one week, the operation's practical limit. Effects on the finished crops downstream aren't modeled.
- **Sow-line labor** uses the operation's estimates: 3-minute seed changes, 6-minute tray-size changes, 180 trays per hour, a 3-person crew and a 40-hour regular week. Other peak-season tasks, such as filling trays and moving flats, aren't modeled.
- **One season.** The method applies to any season's sow schedule, but these results are specific to 2012–13.

## Project structure

```
src/clean.py      Excel sow schedule -> anonymized sown lines
src/load.py       weekly bench load, partial-tray packing, peak breakdown
src/optimize.py   mixed-integer models: scenarios, internal trade-off, plans
src/labor.py      sow-line hours, changeovers, run-size analysis
src/charts.py     README charts
data/processed/   cleaned, anonymized sown lines
outputs/          load profiles, scenarios, move plans, labor tables, charts
```

## Run it

```bash
pip install -r requirements.txt
python src/load.py data/processed/sow_lines.csv outputs/
python src/optimize.py data/processed/sow_lines.csv outputs/
python src/labor.py data/processed/sow_lines.csv outputs/
python src/charts.py outputs/
```

To rebuild from the raw workbook (not included): `python src/clean.py <workbook.xlsx> data/processed/sow_lines.csv`

## Tools

Python, pandas, NumPy, SciPy (HiGHS MILP solver), Matplotlib
