"""Build gold.fact_order_reconciliation: one row per order_id (plus orphan payments).

Order of operations matters:
1. Pre-aggregate items by order_id   -> expected_total = SUM(price + freight_value)
2. Pre-aggregate payments by order_id -> paid_total    = SUM(payment_value)
3. Only then join to orders + customers.
Joining raw items to raw payments first would multiply rows (2 items x 2 payments
= 4 rows) and double-count money. Missing items/payments default to 0.0.
"""
import numpy as np
import pandas as pd

TOLERANCE = 0.01

MATCHED = "MATCHED"
UNPAID_PENDING = "UNPAID_PENDING"
AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
ORPHAN_PAYMENT = "ORPHAN_PAYMENT"


def aggregate_items(items: pd.DataFrame) -> pd.DataFrame:
    return (items.assign(line_total=items["price"] + items["freight_value"])
                 .groupby("order_id", as_index=False)
                 .agg(expected_total=("line_total", "sum"), item_count=("order_item_id", "count")))


def aggregate_payments(payments: pd.DataFrame) -> pd.DataFrame:
    return (payments.groupby("order_id", as_index=False)
                    .agg(paid_total=("payment_value", "sum"),
                         payment_count=("payment_sequential", "count")))


def classify(fact: pd.DataFrame) -> pd.Series:
    """Status rules, checked top to bottom."""
    diff = (fact["expected_total"] - fact["paid_total"]).abs()
    return pd.Series(np.select(
        [
            ~fact["order_exists"],                 # money with no order
            fact["paid_total"] == 0,               # order still waiting for payment
            diff <= TOLERANCE + 1e-9,              # amounts agree (1 cent tolerance)
        ],
        [ORPHAN_PAYMENT, UNPAID_PENDING, MATCHED],
        default=AMOUNT_MISMATCH,
    ), index=fact.index)


def build_fact(orders, items, payments, customers) -> pd.DataFrame:
    items_agg = aggregate_items(items) if not items.empty else \
        pd.DataFrame(columns=["order_id", "expected_total", "item_count"])
    pay_agg = aggregate_payments(payments) if not payments.empty else \
        pd.DataFrame(columns=["order_id", "paid_total", "payment_count"])

    cust_cols = ["customer_id", "customer_unique_id", "customer_city", "customer_state"]
    base = orders.merge(customers[cust_cols] if not customers.empty else pd.DataFrame(columns=cust_cols),
                        on="customer_id", how="left")
    base["order_exists"] = True

    # Payments whose order_id never arrived become their own rows.
    orphans = pay_agg.loc[~pay_agg["order_id"].isin(orders["order_id"]), ["order_id"]].copy()
    orphans["order_exists"] = False

    fact = pd.concat([base, orphans], ignore_index=True)
    fact = fact.merge(items_agg, on="order_id", how="left").merge(pay_agg, on="order_id", how="left")

    for col in ["expected_total", "paid_total"]:
        fact[col] = fact[col].astype("float64").fillna(0.0).round(2)
    for col in ["item_count", "payment_count"]:
        fact[col] = fact[col].fillna(0).astype("int64")
    fact["order_exists"] = fact["order_exists"].astype(bool)

    fact["amount_difference"] = (fact["paid_total"] - fact["expected_total"]).round(2)
    fact["reconciliation_status"] = classify(fact)
    fact = add_delivery_sla(fact)

    ts = pd.to_datetime(fact["order_purchase_timestamp"])
    fact["purchase_year"] = ts.dt.year.fillna(0).astype("int64")     # orphans -> 0
    fact["purchase_month"] = ts.dt.month.fillna(0).astype("int64")
    fact["customer_state"] = fact["customer_state"].fillna("UNKNOWN")
    return fact[COLUMNS]


def add_delivery_sla(fact: pd.DataFrame) -> pd.DataFrame:
    """is_late_delivery and delivery_delay_days; both NULL when not delivered yet."""
    delivered = pd.to_datetime(fact.get("order_delivered_customer_date"))
    estimated = pd.to_datetime(fact.get("order_estimated_delivery_date"))
    known = delivered.notna() & estimated.notna()

    fact["is_late_delivery"] = pd.array([pd.NA] * len(fact), dtype="boolean")
    fact.loc[known, "is_late_delivery"] = delivered[known] > estimated[known]

    # positive = days late, negative = days early (fractional, 2 decimals)
    delay = (delivered - estimated).dt.total_seconds() / 86400
    fact["delivery_delay_days"] = delay.where(known).round(2)
    return fact


COLUMNS = [
    "order_id", "customer_id", "customer_unique_id", "customer_city", "customer_state",
    "order_status", "order_purchase_timestamp",
    "order_delivered_customer_date", "order_estimated_delivery_date",
    "is_late_delivery", "delivery_delay_days",
    "item_count", "payment_count", "expected_total", "paid_total", "amount_difference",
    "reconciliation_status",
    "purchase_year", "purchase_month",
]
