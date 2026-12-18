# Stage 2 – Validation, Deduplication & Quarantine (member-3)

**Goal:** turn raw bronze CSVs into clean, typed, de-duplicated **silver** parquet
tables, and keep every bad row in **quarantine** with the reason it failed.
The job never crashes on bad rows and never silently drops them.

## Flow for one file

```
S3 bronze/ ──event──> SQS ──> Lambda handler.py
                                 │
                                 ├─ parse key  bronze/batch_id=N/<table>/<file>
                                 ├─ read CSV as text            (lake.py)
                                 ├─ validate rows               (validate.py)
                                 │     ├─ bad rows  -> quarantine/<table>/batch_id=N/  + error_reason
                                 │     └─ good rows -> typed (dates, numbers)
                                 ├─ upsert into silver          (silver.py)
                                 │     existing silver + new rows -> drop duplicates on natural key
                                 │     -> parquet partitioned by year / month of purchase
                                 └─ JSON log + CloudWatch metrics (logs.py)
```

## Rules (validate.py)

| Table | Natural key | Quarantined when |
|-------|-------------|------------------|
| orders | `order_id` | missing `order_id`/`customer_id`, unparseable `order_purchase_timestamp`, any other date present but unparseable |
| order_items | `(order_id, order_item_id)` | missing key, `price < 0`, `freight_value < 0`, non-numeric values |
| payments | `(order_id, payment_sequential)` | missing key, `payment_value <= 0`, non-numeric values |
| customers | `customer_id` | missing `customer_id` / `customer_unique_id` |

A row with several problems gets all of them, e.g. `MISSING_ORDER_ID;NON_POSITIVE_PAYMENT_VALUE`.

## Two kinds of failure

| Problem | Example | What happens |
|---------|---------|--------------|
| Bad **row** | `price = -10` | Row goes to `quarantine/`, rest of the file continues |
| Bad **file** | binary garbage, wrong columns | `SchemaError` → handler reports the message as a *batch item failure* → SQS retries → **DLQ**. Other files in the same batch still succeed. |

## Why it is idempotent

`new silver = drop_duplicates(existing silver + new rows, key, keep="last")`, written
with a full overwrite. Replaying a batch adds nothing new, so row counts and totals stay
the same. Quarantine is overwritten per `batch_id`, so a replay does not double it either.

## Run it offline

```bash
python -m ingestion.upload_batches --batch 1 --target ./lake
python -m transform.local_run --batch 1      # same handler as Lambda, fake S3 events
python -m ingestion.upload_batches --batch 2 --target ./lake
python -m transform.local_run --batch 2
python -m pytest -q                          # unit tests
```

On AWS the same code runs in Lambda with `LAKE_ROOT=s3://<bucket>` and writes
through AWS SDK for pandas, which also registers the tables in Glue for Athena
(`silver_orders`, `silver_payments`, `quarantine_payments`, ...).

## Observability

Each file logs one JSON line (`event=file_processed`, `rows_ingested`, `rows_valid`,
`rows_quarantined`, `duplicates_removed`, `duration_ms`) and an EMF document that
CloudWatch turns into metrics `ChronosLedger/RowsIngested`, `RowsQuarantined`, `BatchDuration`.
