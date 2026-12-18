"""Split the raw Olist CSVs into 2 incremental batches.

Batch 1: all orders, order_items, customers + 90% of payments.
         (Payments of 10% of the orders are held back = delayed gateway callbacks.)
Batch 2: the held-back payments + 5% replayed duplicates + ~1% orphan payments
         + ~2% injected invalid rows.

    python -m ingestion.split_batches
"""
import argparse
import json

import numpy as np
import pandas as pd

from ingestion.config import BATCH_DIR, RAW_DIR, SOURCE_FILES, local_batch_file

HOLD_BACK_FRACTION = 0.10


def load_raw() -> dict:
    """Read every source CSV as plain text so no value is changed on the way."""
    return {
        table: pd.read_csv(RAW_DIR / name, dtype=str, keep_default_na=False)
        for table, name in SOURCE_FILES.items()
    }


def build_batch_1(raw: dict, rng: np.random.Generator):
    """Return (batch_1 tables, held-back payments)."""
    payments = raw["payments"]
    paid_orders = payments["order_id"].unique()
    n_hold = int(len(paid_orders) * HOLD_BACK_FRACTION)
    held_orders = rng.choice(paid_orders, size=n_hold, replace=False)
    held_mask = payments["order_id"].isin(held_orders)

    batch_1 = {
        "orders": raw["orders"],
        "order_items": raw["order_items"],
        "customers": raw["customers"],
        "payments": payments[~held_mask],
    }
    return batch_1, payments[held_mask]


def write_batch(batch_id: int, tables: dict) -> dict:
    counts = {}
    for table, df in tables.items():
        path = local_batch_file(batch_id, table)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False)
        counts[table] = len(df)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)

    raw = load_raw()
    batch_1, held_payments = build_batch_1(raw, rng)
    manifest = {"batch_1": write_batch(1, batch_1), "held_back_payments": len(held_payments)}

    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    (BATCH_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
