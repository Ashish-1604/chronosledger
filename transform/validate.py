"""Row-level validation: split a raw bronze table into valid and invalid rows.

Bad rows are never dropped and never crash the job. They go to quarantine/
with an `error_reason` column (several reasons are joined with ';').
"""
import pandas as pd


class SchemaError(ValueError):
    """The file itself is unusable (wrong/missing columns). Sent to the DLQ."""


# One entry per table: columns kept, natural key, and the type rules.
TABLES = {
    "orders": {
        "columns": ["order_id", "customer_id", "order_status", "order_purchase_timestamp",
                    "order_approved_at", "order_delivered_customer_date",
                    "order_estimated_delivery_date"],
        "keys": ["order_id"],
        "required": ["order_id", "customer_id"],
        "timestamps_required": ["order_purchase_timestamp"],
        "timestamps_optional": ["order_approved_at", "order_delivered_customer_date",
                                "order_estimated_delivery_date"],
        "ints": [], "non_negative": [], "positive": [],
    },
    "order_items": {
        "columns": ["order_id", "order_item_id", "product_id", "seller_id", "price", "freight_value"],
        "keys": ["order_id", "order_item_id"],
        "required": ["order_id", "order_item_id"],
        "timestamps_required": [], "timestamps_optional": [],
        "ints": ["order_item_id"], "non_negative": ["price", "freight_value"], "positive": [],
    },
    "payments": {
        "columns": ["order_id", "payment_sequential", "payment_type", "payment_installments",
                    "payment_value"],
        "keys": ["order_id", "payment_sequential"],
        "required": ["order_id", "payment_sequential"],
        "timestamps_required": [], "timestamps_optional": [],
        "ints": ["payment_sequential", "payment_installments"], "non_negative": [],
        "positive": ["payment_value"],
    },
    "customers": {
        "columns": ["customer_id", "customer_unique_id", "customer_city", "customer_state"],
        "keys": ["customer_id"],
        "required": ["customer_id", "customer_unique_id"],
        "timestamps_required": [], "timestamps_optional": [],
        "ints": [], "non_negative": [], "positive": [],
    },
}


def _parse_ts(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values, format="%Y-%m-%d %H:%M:%S", errors="coerce")


def validate(table: str, raw: pd.DataFrame):
    """Return (valid_typed_df, invalid_raw_df_with_error_reason)."""
    if table not in TABLES:
        raise SchemaError(f"unknown table '{table}'")
    spec = TABLES[table]
    missing = [c for c in spec["columns"] if c not in raw.columns]
    if missing:
        raise SchemaError(f"{table}: missing columns {missing}")

    text = raw[spec["columns"]].astype(str).apply(lambda s: s.str.strip())
    typed = text.copy()
    problems = []  # list of (boolean mask, reason)

    for col in spec["required"]:
        problems.append((text[col] == "", f"MISSING_{col.upper()}"))

    for col in spec["timestamps_required"]:
        typed[col] = _parse_ts(text[col])
        problems.append((typed[col].isna(), f"INVALID_{col.upper()}"))
    for col in spec["timestamps_optional"]:
        typed[col] = _parse_ts(text[col])
        problems.append((typed[col].isna() & (text[col] != ""), f"INVALID_{col.upper()}"))

    for col in spec["ints"]:
        typed[col] = pd.to_numeric(text[col], errors="coerce")
        problems.append((typed[col].isna() & (text[col] != ""), f"INVALID_{col.upper()}"))
    for col in spec["non_negative"]:
        typed[col] = pd.to_numeric(text[col], errors="coerce")
        problems.append((typed[col].isna(), f"INVALID_{col.upper()}"))
        problems.append((typed[col] < 0, f"NEGATIVE_{col.upper()}"))
    for col in spec["positive"]:
        typed[col] = pd.to_numeric(text[col], errors="coerce")
        problems.append((typed[col].isna(), f"INVALID_{col.upper()}"))
        problems.append((typed[col] <= 0, f"NON_POSITIVE_{col.upper()}"))

    reasons = pd.Series("", index=text.index)
    for mask, reason in problems:
        mask = mask.fillna(False).astype(bool)
        reasons[mask] = reasons[mask].where(reasons[mask] == "", reasons[mask] + ";") + reason

    bad = reasons != ""
    invalid = text[bad].copy()
    invalid["error_reason"] = reasons[bad]

    valid = typed[~bad].copy()
    for col in spec["ints"]:
        valid[col] = valid[col].astype("Int64")
    for col in spec["non_negative"] + spec["positive"]:
        valid[col] = valid[col].astype("float64")
    return valid.reset_index(drop=True), invalid.reset_index(drop=True)
