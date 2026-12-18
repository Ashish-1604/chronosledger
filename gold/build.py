"""Rebuild the gold tables from silver after every processed batch.

Why a full recompute instead of patching rows: silver is the single source of
truth and is already de-duplicated, so recomputing gives the same answer no
matter how often it runs (idempotent) and in which order files arrived. An
order that was UNPAID_PENDING after batch 1 automatically turns MATCHED /
AMOUNT_MISMATCH once its delayed payment reaches silver in batch 2.
At Olist scale (~100k orders) this takes seconds inside one Lambda call.
"""
import time

from gold.kpis import build_state_monthly_kpis
from gold.reconcile import build_fact
from transform import lake
from transform.logs import log
from transform.silver import dedupe

PARTITIONS = ["purchase_year", "purchase_month"]
SILVER_PARTITIONS = ("year", "month")


def _dedupe(df, table):
    return dedupe(df, table) if not df.empty else df


def rebuild_gold() -> dict:
    started = time.time()
    # dedupe on read: while another Lambda replaces a table, old and new files
    # can exist together for a moment
    silver = {t: _dedupe(lake.read_table("silver", t, drop=SILVER_PARTITIONS), t)
              for t in ["orders", "order_items", "payments", "customers"]}
    if silver["orders"].empty and silver["payments"].empty:
        log("gold_skipped", reason="silver is empty")
        return {}

    fact = build_fact(silver["orders"], silver["order_items"], silver["payments"], silver["customers"])
    kpis = build_state_monthly_kpis(fact)
    lake.write_table(fact, "gold", "fact_order_reconciliation", PARTITIONS)
    lake.write_table(kpis, "gold", "agg_state_monthly_kpis", PARTITIONS)

    summary = {
        "fact_rows": len(fact),
        "kpi_rows": len(kpis),
        "status_counts": fact["reconciliation_status"].value_counts().to_dict(),
        "gmv_expected_total": round(float(fact["expected_total"].sum()), 2),
        "total_paid": round(float(fact["paid_total"].sum()), 2),
        "duration_ms": int((time.time() - started) * 1000),
    }
    log("gold_rebuilt", **summary)
    return summary
