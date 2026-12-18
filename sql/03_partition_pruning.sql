-- Demo 3: Partition pruning. Run each query separately and compare
-- "Data scanned" (Athena console) or bytes printed by sql/run_query.py.

-- (a) full scan: reads every partition
SELECT customer_state, COUNT(*) AS orders, ROUND(SUM(expected_total), 2) AS gmv
FROM chronosledger.fact_order_reconciliation
GROUP BY customer_state;

-- (b) one month: Athena only opens purchase_year=2018/purchase_month=3
SELECT customer_state, COUNT(*) AS orders, ROUND(SUM(expected_total), 2) AS gmv
FROM chronosledger.fact_order_reconciliation
WHERE purchase_year = 2018 AND purchase_month = 3
GROUP BY customer_state;
