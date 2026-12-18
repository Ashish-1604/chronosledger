-- Demo 1: Batch 1 -> Batch 2 state transition.
-- Run after batch 1 (expect UNPAID_PENDING rows) and again after batch 2
-- (UNPAID_PENDING disappears; those orders are now MATCHED / AMOUNT_MISMATCH).
SELECT reconciliation_status,
       COUNT(*)                      AS orders,
       ROUND(SUM(expected_total), 2) AS expected_total,
       ROUND(SUM(paid_total), 2)     AS paid_total
FROM chronosledger.fact_order_reconciliation
GROUP BY reconciliation_status
ORDER BY orders DESC;
