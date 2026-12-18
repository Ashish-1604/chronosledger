"""Shared names and paths for the ingestion stage.

Every other stage relies on the bronze layout defined here:

    bronze/batch_id=<N>/<table>/<table>.csv
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Where the Kaggle (or generated sample) CSVs live.
RAW_DIR = REPO_ROOT / "data" / "raw"

# Where the splitter writes the two simulated incremental batches.
BATCH_DIR = REPO_ROOT / "data" / "batches"

# Logical table name -> original Olist file name.
SOURCE_FILES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "customers": "olist_customers_dataset.csv",
}

# Upload order: parents first, so payments land after the orders they pay for.
UPLOAD_ORDER = ["orders", "customers", "order_items", "payments"]


def bronze_key(batch_id: int, table: str) -> str:
    """Object key of one table's file inside the bronze landing zone."""
    return f"bronze/batch_id={batch_id}/{table}/{table}.csv"


def local_batch_file(batch_id: int, table: str) -> Path:
    """Local path of one table's file for a batch (mirrors the bronze layout)."""
    return BATCH_DIR / f"batch_id={batch_id}" / table / f"{table}.csv"
