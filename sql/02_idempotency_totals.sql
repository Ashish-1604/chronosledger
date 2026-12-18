-- Demo 2: Idempotency proof.
-- Run, re-upload batch 2, wait ~1 minute, run again: every number must be identical.
SELECT COUNT(*)                       AS fact_rows,
       COUNT(DISTINCT order_id)       AS distinct_orders,
       ROUND(SUM(expected_total), 2)  AS gmv_expected_total,
       ROUND(SUM(paid_total), 2)      AS total_paid
FROM chronosledger.fact_order_reconciliation;
