# Stage 1 – Ingestion (member-2)

**Goal:** simulate two incremental batches from separate backend services and land
them, unchanged, in the `bronze/` zone. Landing a file is what starts the pipeline.

## Files

| File | What it does |
|------|--------------|
| `config.py` | Table names, Olist file names, and the bronze layout `bronze/batch_id=<N>/<table>/<table>.csv` |
| `generate_sample_data.py` | Writes Olist-shaped CSVs into `data/raw/` when the Kaggle files are not downloaded |
| `split_batches.py` | Splits the raw CSVs into batch 1 and batch 2 under `data/batches/` |
| `upload_batches.py` | Uploads one batch to S3 `bronze/` (or a local `./lake` folder); `--poison` uploads a broken file for the DLQ demo |

## What goes into each batch

| Batch | Contents | Why |
|-------|----------|-----|
| 1 | All orders, order_items, customers + payments of 90% of orders | Payments of 10% of orders are held back, like late payment-gateway callbacks |
| 2 | The held-back payments | Late callbacks finally arrive |
|   | + 5% replayed rows of every table | Network retries create duplicates |
|   | + ~1% orphan payments (made-up `order_id`) | Payment with no order |
|   | + ~2% invalid rows (null key, negative price/freight, payment ≤ 0, bad timestamp) | Upstream bugs |

Payments are held back **per order**, so those orders are clearly `UNPAID_PENDING`
after batch 1 and become `MATCHED` / `AMOUNT_MISMATCH` after batch 2.

## How to run

```bash
# 1. Data: download the Kaggle Olist dataset and copy the 4 CSVs into data/raw/
#    ... or generate a sample with the same columns:
python -m ingestion.generate_sample_data --orders 3000

# 2. Split into two batches (writes data/batches/ and manifest.json with row counts)
python -m ingestion.split_batches

# 3. Upload a batch (S3 starts the cloud pipeline; ./lake is the offline mode)
python -m ingestion.upload_batches --batch 1 --target s3://<bucket>
python -m ingestion.upload_batches --batch 2 --target s3://<bucket>

# DLQ demo: a file the processor cannot read
python -m ingestion.upload_batches --poison --target s3://<bucket>
```

## Design choices

- **Bronze is raw.** Files are copied byte for byte; cleaning happens later, so a bad
  rule can always be re-run from bronze.
- **Fixed keys per batch.** Re-uploading a batch overwrites the same object keys, which
  helps the idempotency demo.
- **Seeded randomness** (`--seed`), so every teammate gets the same batches.
- **No credentials in code.** boto3 uses the AWS CLI profile of whoever runs it.
