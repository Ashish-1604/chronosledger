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


DUPLICATE_FRACTION = 0.05
ORPHAN_FRACTION = 0.01
INVALID_FRACTION = 0.02

# One corruption per kind of bad row the transform stage must catch.
CORRUPTIONS = {
    "orders": [
        ("order_id", ""),                                       # missing primary key
        ("order_purchase_timestamp", "2018-02-30 25:61:00"),    # impossible date
        ("order_purchase_timestamp", "not-a-date"),             # malformed timestamp
    ],
    "order_items": [
        ("price", "NEGATE"),                                    # price < 0
        ("freight_value", "NEGATE"),                            # freight_value < 0
        ("order_id", ""),                                       # missing key
    ],
    "payments": [
        ("payment_value", "0"),                                 # payment_value <= 0
        ("payment_value", "-12.50"),                            # payment_value < 0
        ("order_id", ""),                                       # missing key
    ],
    "customers": [
        ("customer_id", ""),                                    # missing primary key
    ],
}


def replay_duplicates(tables: dict, rng: np.random.Generator) -> dict:
    """5% of batch-1 rows sent again, like a network retry."""
    seed = int(rng.integers(1_000_000))
    return {t: df.sample(frac=DUPLICATE_FRACTION, random_state=seed) for t, df in tables.items()}


def make_orphan_payments(payments: pd.DataFrame, orders: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """~1% payments whose order_id does not exist anywhere."""
    n = max(1, int(len(payments) * ORPHAN_FRACTION))
    orphans = payments.sample(n=n, random_state=int(rng.integers(1_000_000))).copy()
    known = set(orders["order_id"])
    new_ids = []
    while len(new_ids) < n:
        candidate = f"{int(rng.integers(2**63)):016x}{int(rng.integers(2**63)):016x}"
        if candidate not in known:
            new_ids.append(candidate)
    orphans["order_id"] = new_ids
    orphans["payment_sequential"] = "1"
    return orphans


def make_invalid_rows(table: str, source: pd.DataFrame, n: int, rng: np.random.Generator) -> pd.DataFrame:
    """Copy n real rows and break one field in each of them."""
    bad = source.sample(n=n, replace=n > len(source), random_state=int(rng.integers(1_000_000))).copy()
    kinds = CORRUPTIONS[table]
    for i, idx in enumerate(bad.index.tolist()):
        column, value = kinds[i % len(kinds)]
        pos = bad.columns.get_loc(column)
        if value == "NEGATE":
            value = f"-{bad.iat[i, pos]}"
        bad.iat[i, pos] = value
    return bad


def build_batch_2(raw: dict, batch_1: dict, held_payments: pd.DataFrame, rng: np.random.Generator) -> dict:
    duplicates = replay_duplicates(batch_1, rng)
    batch_2 = {
        "orders": duplicates["orders"],
        "order_items": duplicates["order_items"],
        "customers": duplicates["customers"],
        "payments": pd.concat([
            held_payments,
            duplicates["payments"],
            make_orphan_payments(raw["payments"], raw["orders"], rng),
        ]),
    }
    for table, df in batch_2.items():
        n_bad = max(1, round(len(df) * INVALID_FRACTION))
        bad = make_invalid_rows(table, raw[table], n_bad, rng)
        # shuffle so bad rows are mixed in, not all at the end
        batch_2[table] = pd.concat([df, bad]).sample(frac=1, random_state=int(rng.integers(1_000_000)))
    return batch_2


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
    batch_2 = build_batch_2(raw, batch_1, held_payments, rng)
    manifest = {
        "batch_1": write_batch(1, batch_1),
        "batch_2": write_batch(2, batch_2),
        "held_back_payments": len(held_payments),
    }

    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    (BATCH_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
