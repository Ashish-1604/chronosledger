# ChronosLedger – Event-Driven Order Reconciliation & SLA Lakehouse

An automated, decoupled data lakehouse on AWS for the Olist Brazilian e-commerce
dataset. It ingests incremental batches, quarantines bad rows, de-duplicates
replays, reconciles every order against its payments, tracks delivery SLAs and
serves cost-optimised SQL through Athena. Pure data engineering: no AI/ML models.

## Architecture

```mermaid
flowchart LR
    U[upload_batches.py] -->|CSV| B[(S3 bronze/)]
    B -->|ObjectCreated event| Q[SQS queue]
    Q -->|batch of messages| L[Lambda processor]
    Q -.->|after 2 failed tries| D[SQS DLQ]
    L -->|bad rows + error_reason| QU[(S3 quarantine/)]
    L -->|clean, deduped parquet| S[(S3 silver/)]
    S --> G[(S3 gold/)]
    L -.->|tables + partitions| C[Glue Data Catalog]
    C --> A[Athena workgroup]
    L -.->|JSON logs + EMF metrics| CW[CloudWatch]
```

| Layer | Path | Format | Partitioned by |
|-------|------|--------|----------------|
| Bronze (raw landing) | `bronze/batch_id=N/<table>/<table>.csv` | CSV, as received | batch |
| Quarantine | `quarantine/<table>/batch_id=N/` | Parquet + `error_reason` | batch |
| Silver (clean) | `silver/<table>/year=YYYY/month=M/` | Parquet | purchase year / month |
| Gold (curated) | `gold/<table>/purchase_year=YYYY/purchase_month=M/` | Parquet | purchase year / month |

## Team and ownership

| Branch | Owner | Stage | Read more |
|--------|-------|-------|-----------|
| `member-2` | Member 2 | Stage 1 – batch splitter, bronze uploader | [ingestion/README.md](ingestion/README.md) |
| `member-3` | Member 3 | Stage 2 – validation, quarantine, dedup, silver, Lambda handler | [transform/README.md](transform/README.md) |
| `me` | Team lead | Stage 3 – reconciliation, SLA, KPIs (gold), this README | [gold/README.md](gold/README.md) |
| `member-4` | Member 4 | Stage 4 – Terraform IaC, IAM, SQS/DLQ, lifecycle, Athena SQL | [infra/README.md](infra/README.md), [sql/README.md](sql/README.md) |

Each branch was merged into `main` through its own pull request, in data-flow order.

## Repository layout

```
ingestion/   generate sample data, split into 2 batches, upload to bronze
transform/   Lambda handler, validation, quarantine, silver upsert, logs
gold/        reconciliation fact table, state/month KPIs, gold rebuild
infra/       Terraform: S3, SQS + DLQ, Lambda, IAM, Glue, Athena, lifecycle
sql/         Athena queries for the live demo
tests/       pytest unit tests
```

## Quick start (offline, no AWS needed)

```bash
pip install -r requirements.txt
python -m ingestion.generate_sample_data --orders 3000   # or copy the 4 Kaggle CSVs to data/raw/
python -m ingestion.split_batches

python -m ingestion.upload_batches --batch 1 --target ./lake
python -m transform.local_run --batch 1        # look for UNPAID_PENDING in the gold_rebuilt log
python -m ingestion.upload_batches --batch 2 --target ./lake
python -m transform.local_run --batch 2        # UNPAID_PENDING is gone
python -m transform.local_run --batch 2        # replay: same counts and totals
python -m pytest -q
```

## Run on AWS

See [infra/README.md](infra/README.md): `terraform apply`, then upload batches with
`--target s3://<bucket>` and query in Athena with the files in `sql/`.

## Demo checklist → where it is proven

| Panel asks for | How we show it |
|----------------|----------------|
| IaC & security | `infra/*.tf`; Lambda role can only read `bronze/`, write `silver/ quarantine/ gold/`; no keys anywhere in the repo |
| Batch 1 → 2 transition | `sql/01_reconciliation_status.sql` after each batch: UNPAID_PENDING → MATCHED / AMOUNT_MISMATCH |
| Idempotency | re-upload batch 2, `sql/02_idempotency_totals.sql` returns the same rows and totals |
| Quarantine & DLQ | `sql/04_quarantine.sql` shows `error_reason`; `upload_batches --poison` lands in the DLQ while other files keep processing |
| Partition pruning | `sql/03_partition_pruning.sql` + `sql/run_query.py` prints bytes scanned: one month vs all months |

## Key design decisions

- **Event-driven and decoupled:** S3 → SQS → Lambda. SQS buffers bursts, retries failures,
  and isolates poison messages in a DLQ (partial batch failure, so good files still pass).
- **Idempotent by design:** silver = dedupe(existing + new) on natural keys with overwrite;
  gold is recomputed from silver. Replays never inflate counts.
- **Never lose data:** bad rows go to quarantine with a reason; bronze keeps the raw file
  for 30 days (lifecycle rule) so anything can be re-processed.
- **Cost:** Parquet + partitions mean Athena scans less; the Athena workgroup caps bytes per
  query; everything else fits the AWS free tier at this data size.
- **Observability:** one JSON log line per file and EMF metrics `RowsIngested`,
  `RowsQuarantined`, `BatchDuration`.

## Known limitations

- Gold is fully recomputed each batch (seconds at 100k orders). At larger scale we would
  only rewrite the partitions touched by the batch.
- Silver partitions of items/payments are derived from their order at write time; a row
  that arrives before its order stays in `year=0` until that table is written again
  (gold is not affected because it joins on `order_id`).
