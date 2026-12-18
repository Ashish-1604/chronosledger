"""Build gold.agg_state_monthly_kpis from fact_order_reconciliation.

Grain: purchase_year x purchase_month x customer_state.
Orphan payments are left out: they have no order, so no state and no month.
"""
import pandas as pd

from gold.reconcile import AMOUNT_MISMATCH, ORPHAN_PAYMENT

GROUP = ["purchase_year", "purchase_month", "customer_state"]


def build_state_monthly_kpis(fact: pd.DataFrame) -> pd.DataFrame:
    orders = fact[fact["reconciliation_status"] != ORPHAN_PAYMENT].copy()
    orders["is_mismatch"] = orders["reconciliation_status"] == AMOUNT_MISMATCH
    orders["is_delivered"] = orders["is_late_delivery"].notna()
    orders["is_late"] = orders["is_late_delivery"].fillna(False).astype(bool)

    kpis = orders.groupby(GROUP, as_index=False).agg(
        total_orders=("order_id", "count"),
        gmv_expected_total=("expected_total", "sum"),
        total_paid=("paid_total", "sum"),
        unique_customers=("customer_unique_id", "nunique"),
        mismatch_orders=("is_mismatch", "sum"),
        delivered_orders=("is_delivered", "sum"),
        late_orders=("is_late", "sum"),
    )
    kpis["gmv_expected_total"] = kpis["gmv_expected_total"].round(2)
    kpis["total_paid"] = kpis["total_paid"].round(2)
    kpis["mismatch_rate_pct"] = (100 * kpis["mismatch_orders"] / kpis["total_orders"]).round(2)
    late = 100 * kpis["late_orders"] / kpis["delivered_orders"].where(kpis["delivered_orders"] > 0)
    kpis["late_delivery_rate_pct"] = late.round(2)
    for col in ["mismatch_orders", "delivered_orders", "late_orders"]:
        kpis[col] = kpis[col].astype("int64")
    return kpis
