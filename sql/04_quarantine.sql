-- Demo 4: Quarantine proof - invalid rows are kept with the reason they failed.
SELECT 'orders' AS source_table, error_reason, COUNT(*) AS rows_quarantined
FROM chronosledger.quarantine_orders GROUP BY error_reason
UNION ALL
SELECT 'order_items', error_reason, COUNT(*) FROM chronosledger.quarantine_order_items GROUP BY error_reason
UNION ALL
SELECT 'payments', error_reason, COUNT(*) FROM chronosledger.quarantine_payments GROUP BY error_reason
UNION ALL
SELECT 'customers', error_reason, COUNT(*) FROM chronosledger.quarantine_customers GROUP BY error_reason
ORDER BY source_table, rows_quarantined DESC;
