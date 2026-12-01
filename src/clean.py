"""Clean the 2012-13 sow schedule into one anonymized table of sown lines.

The sow schedule lists everything that was sown: customer orders, the greenhouse's own
(internal) plugs for its finished crops, and overstart (extra plugs sown to patch empty cells).

Usage: python src/clean.py data/raw/2013_Plug_Orders.xlsx data/processed/sow_lines.csv
"""
import re
import sys
import numpy as np
import pandas as pd

COLS = ["sow_label", "ship_label", "item_no", "crop", "variety", "sow_trays", "sown",
        "sow_date_actual", "seeds", "tray_size", "order_id", "customer", "ordered_trays",
        "overstart_trays", "notes"]


def week_date(label):
    """'[5] 1/28' -> 2013-01-28. Season runs Aug 2012 - Jul 2013."""
    if isinstance(label, (pd.Timestamp, np.datetime64)) or hasattr(label, "isoformat"):
        return pd.Timestamp(label).normalize()    # a few weeks were typed as full dates
    m = re.search(r"\]\s*(\d+)/(\d+)", str(label))
    if not m:
        return pd.NaT
    month, day = int(m.group(1)), int(m.group(2))
    return pd.Timestamp(2012 if month >= 8 else 2013, month, day)


def load_sow_schedule(path):
    xl = pd.ExcelFile(path)
    sheet = [s for s in xl.sheet_names if s.strip() == "Sow Schedule"][0]
    raw = pd.read_excel(path, sheet_name=sheet, header=None).iloc[:, :15]
    raw.columns = COLS
    return raw[pd.to_numeric(raw["sow_trays"], errors="coerce").notna()].copy()


def classify(customer):
    c = customer.lower()
    if "lfg" in c:
        return "internal"
    if any(k in c for k in ("patcher", "germ test")) or c.startswith("br"):
        return "other"
    return "customer"


def clean(df):
    df = df.copy()
    n0 = len(df)
    df["sow_date"] = df["sow_label"].map(week_date)
    df["ship_date"] = df["ship_label"].map(week_date)
    for c in ("sow_trays", "ordered_trays", "overstart_trays", "tray_size"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["ordered_trays"] = df["ordered_trays"].fillna(df["sow_trays"] - df["overstart_trays"].fillna(0))
    df["overstart_trays"] = df["overstart_trays"].fillna(0)
    # 513-522 are spreadsheet auto-fill typos for 512-cell trays
    df.loc[df["tray_size"].between(513, 530), "tray_size"] = 512
    df["crop"] = df["crop"].fillna("").astype(str).str.strip().str.title()
    df["variety"] = df["variety"].fillna("").astype(str).str.strip()
    df.loc[df["variety"].isin(["", "nan"]), "variety"] = df["crop"] + " (unspecified)"
    df["variety"] = df["variety"].str.replace("LFG", "House", regex=False)
    df["customer"] = df["customer"].fillna("").astype(str).str.strip()
    # blank tray sizes: use the size most often sown for that variety, then that crop
    size_by_var = df.dropna(subset=["tray_size"]).groupby("variety")["tray_size"].agg(lambda x: x.mode().iloc[0])
    size_by_crop = df.dropna(subset=["tray_size"]).groupby("crop")["tray_size"].agg(lambda x: x.mode().iloc[0])
    df["tray_size_filled"] = df["tray_size"].isna()
    df["tray_size"] = df["tray_size"].fillna(df["variety"].map(size_by_var)).fillna(df["crop"].map(size_by_crop))

    df = df[df["sow_date"].notna() & df["ship_date"].notna() & df["tray_size"].notna()]
    df = df[(df["ship_date"] > df["sow_date"]) & (df["sow_trays"] > 0)]
    n_dropped = n0 - len(df)

    df["source"] = df["customer"].map(classify)
    df["grow_weeks"] = ((df["ship_date"] - df["sow_date"]).dt.days // 7).astype(int)

    # Anonymize customers: C001 = largest by trays. Internal plugs are labeled INTERNAL.
    cust = df[df["source"] == "customer"]
    key = cust["customer"].str.lower()
    rank = cust.groupby(key)["ordered_trays"].sum().sort_values(ascending=False)
    codes = {c: f"C{i+1:03d}" for i, c in enumerate(rank.index)}
    df["customer_code"] = np.select([df["source"] == "customer", df["source"] == "internal"],
                                    [df["customer"].str.lower().map(codes), "INTERNAL"], "OTHER")

    # Movable lots. A customer lot is one order shipping in one week; an internal lot is
    # one crop's internal plugs sown and moved out in the same weeks.
    oid = pd.to_numeric(df["order_id"], errors="coerce")
    oid_str = oid.astype("Int64").astype(str)
    ship = df["ship_date"].dt.strftime("%Y%m%d")
    sow = df["sow_date"].dt.strftime("%Y%m%d")
    df["lot_id"] = np.select(
        [(df["source"] == "customer") & oid.notna(), df["source"] == "customer", df["source"] == "internal"],
        ["CUST_" + oid_str + "_" + ship, "CUST_" + df["customer_code"].astype(str) + "_" + ship,
         "INT_" + sow + "_" + ship + "_" + df["crop"].str.replace(" ", "")],
        "OTH_" + df.index.astype(str))

    out = df[["lot_id", "source", "customer_code", "sow_date", "ship_date", "grow_weeks", "crop",
              "variety", "tray_size", "ordered_trays", "overstart_trays", "sow_trays"]]
    out = out.sort_values(["sow_date", "lot_id"]).reset_index(drop=True)
    report = {"lines": len(out), "dropped_unparsable": n_dropped,
              "trays_sown": round(out["sow_trays"].sum(), 1),
              "by_source_trays": out.groupby("source")["sow_trays"].sum().round(0).to_dict(),
              "overstart_trays": round(out["overstart_trays"].sum(), 1),
              "lots": out.groupby("source")["lot_id"].nunique().to_dict(),
              "tray_sizes_filled": int(df["tray_size_filled"].sum()),
              "customers": int(out.loc[out.source == "customer", "customer_code"].nunique())}
    return out, report


if __name__ == "__main__":
    out, report = clean(load_sow_schedule(sys.argv[1]))
    out.to_csv(sys.argv[2], index=False, date_format="%Y-%m-%d")
    for k, v in report.items():
        print(f"{k}: {v}")
