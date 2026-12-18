"""Merge validated rows into the silver tables (idempotent upsert).

new silver = dedupe(existing silver + new valid rows) on the natural key,
keeping the latest copy. Uploading the same file twice therefore produces the
same silver table: counts and totals never grow from a replay.

All silver tables are partitioned by year / month of the order's
order_purchase_timestamp (items, payments and customers look it up through
their order). Rows whose order is unknown (orphans) go to year=0 / month=0.
"""
import pandas as pd

from transform import lake
from transform.validate import TABLES

PARTITIONS = ["year", "month"]


def dedupe(df: pd.DataFrame, table: str) -> pd.DataFrame:
    return df.drop_duplicates(subset=TABLES[table]["keys"], keep="last").reset_index(drop=True)


def add_partitions(df: pd.DataFrame, table: str, orders: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if table == "orders":
        ts = df["order_purchase_timestamp"]
    else:
        join_col = "customer_id" if table == "customers" else "order_id"
        if orders.empty:
            ts = pd.Series(pd.NaT, index=df.index, dtype="datetime64[us]")
        else:
            lookup = orders.drop_duplicates(join_col).set_index(join_col)["order_purchase_timestamp"]
            ts = pd.to_datetime(df[join_col].map(lookup))
    df["year"] = ts.dt.year.fillna(0).astype("int64")
    df["month"] = ts.dt.month.fillna(0).astype("int64")
    return df


def merge_into_silver(table: str, valid: pd.DataFrame) -> dict:
    """Upsert valid rows into silver/<table>. Returns simple counts for logging."""
    existing = lake.read_table("silver", table, drop=tuple(PARTITIONS))
    frames = [f for f in (existing, valid) if not f.empty]
    if not frames:
        return {"silver_rows": 0, "duplicates_removed": 0}
    combined = pd.concat(frames, ignore_index=True)
    merged = dedupe(combined, table)

    orders = merged if table == "orders" else lake.read_table("silver", "orders", drop=tuple(PARTITIONS))
    lake.write_table(add_partitions(merged, table, orders), "silver", table, PARTITIONS)
    return {"silver_rows": len(merged), "duplicates_removed": len(combined) - len(merged)}


def write_quarantine(table: str, invalid: pd.DataFrame, batch_id: str, source: str) -> int:
    """Store invalid rows of one source file. Re-running overwrites the same partition."""
    if invalid.empty:
        return 0
    out = invalid.copy()
    out["source_file"] = source
    out["batch_id"] = str(batch_id)
    lake.write_partition(out, "quarantine", table, "batch_id")
    return len(out)
