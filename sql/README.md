# SQL serving with Athena (member-4)

Tables are registered automatically in the Glue database `chronosledger` by the Lambda:

| Table | Layer | Partitions |
|-------|-------|------------|
| `fact_order_reconciliation`, `agg_state_monthly_kpis` | gold | `purchase_year`, `purchase_month` |
| `silver_orders`, `silver_order_items`, `silver_payments`, `silver_customers` | silver | `year`, `month` |
| `quarantine_orders`, `quarantine_order_items`, `quarantine_payments`, `quarantine_customers` | quarantine | `batch_id` |

Run any file with `python sql/run_query.py <file>` (prints rows + bytes scanned) or paste
it into the Athena console with workgroup `chronosledger-wg`.

| File | Demo |
|------|------|
| `01_reconciliation_status.sql` | Batch 1 → 2: UNPAID_PENDING turns into MATCHED / AMOUNT_MISMATCH |
| `02_idempotency_totals.sql` | Same numbers before and after re-uploading batch 2 |
| `03_partition_pruning.sql` | Bytes scanned: all months vs one month |
| `04_quarantine.sql` | Invalid rows grouped by `error_reason` |
| `05_state_monthly_kpis.sql` | Gold KPIs for one month |
| `06_payment_method_view.sql` / `07_...` | Payment-method breakdown view over silver payments |

## Results from our AWS run (3,000 sample orders)

| Check | Result |
|-------|--------|
| After batch 1 | MATCHED 2631, UNPAID_PENDING 300, AMOUNT_MISMATCH 69 |
| After batch 2 | MATCHED 2921, AMOUNT_MISMATCH 79, ORPHAN_PAYMENT 34 |
| Replay batch 2 | 3034 rows, GMV 1,058,844.98, paid 1,067,313.19 – unchanged |
| Partition pruning | full scan 24,695 bytes vs one month 1,258 bytes (~20x less) |
| Quarantine | 23 rows with reasons such as `NON_POSITIVE_PAYMENT_VALUE`, `MISSING_ORDER_ID` |
| DLQ | poison file ended in the DLQ; the batch 2 replay in the same minute still succeeded |
