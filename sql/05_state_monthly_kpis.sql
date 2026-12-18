-- Gold KPI table: top states by GMV for one month (partition-pruned).
SELECT customer_state, total_orders, gmv_expected_total, total_paid,
       unique_customers, mismatch_rate_pct, late_delivery_rate_pct
FROM chronosledger.agg_state_monthly_kpis
WHERE purchase_year = 2018 AND purchase_month = 5
ORDER BY gmv_expected_total DESC
LIMIT 10;
