# Stage 3 – Reconciliation & Curated Gold Tables (me / team lead)

**Goal:** answer the business question "has every order been paid correctly, and was it
delivered on time?" with two analytics-ready tables in `gold/`, partitioned by
`purchase_year` / `purchase_month`.

## 1. `fact_order_reconciliation` (1 row per order_id)

Built in `reconcile.py`:

1. **Pre-aggregate items** per order: `expected_total = SUM(price + freight_value)`
2. **Pre-aggregate payments** per order: `paid_total = SUM(payment_value)`
3. **Then join** to orders and customers. Missing totals become `0.0`.

> Why first aggregate? An order with 2 items and 2 payments would become 4 rows if raw
> items were joined to raw payments, and money would be counted twice.

**Status rules** (checked top to bottom):

| Status | Rule |
|--------|------|
| `ORPHAN_PAYMENT` | payment exists, but no order with that `order_id` |
| `UNPAID_PENDING` | order exists, `paid_total = 0` |
| `MATCHED` | order exists, `|expected_total − paid_total| ≤ 0.01` |
| `AMOUNT_MISMATCH` | both exist, difference > 0.01 |

**Delivery SLA:** `is_late_delivery = delivered > estimated`,
`delivery_delay_days = (delivered − estimated)` in days (negative = early).
Both stay **NULL** when the order is not delivered yet.

Orphan payments have no purchase date, so they sit in partition `purchase_year=0/purchase_month=0`.

## 2. `agg_state_monthly_kpis` (year × month × state)

Built in `kpis.py` from the fact table (orphans excluded): `total_orders`,
`gmv_expected_total`, `total_paid`, `unique_customers` (`COUNT DISTINCT customer_unique_id`,
so a repeat buyer counts once), `mismatch_rate_pct`, `late_delivery_rate_pct`
(late ÷ delivered orders).

The payment-method breakdown is an Athena view over `silver_payments` (see `sql/`).

## 3. Incremental state update (`build.py`)

After every processed batch the Lambda calls `rebuild_gold()`, which recomputes both
tables from silver. Silver is already de-duplicated, so:

| Run | Result on the sample data (3,000 orders) |
|-----|------------------------------------------|
| after batch 1 | MATCHED 2631, **UNPAID_PENDING 300**, AMOUNT_MISMATCH 69 |
| after batch 2 | MATCHED 2921, AMOUNT_MISMATCH 79, ORPHAN_PAYMENT 34 – **0 pending** |
| batch 2 again | identical counts and totals (idempotent) |

## Run / test

```bash
python -m transform.local_run --batch 1   # gold is rebuilt at the end of each run
python -m pytest -q tests/test_gold.py
```
