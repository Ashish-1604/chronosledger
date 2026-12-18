# Stage 4 – Infrastructure as Code, Security & Cost (member-4)

Everything in AWS is created by Terraform from this folder. Nothing was clicked in the
console, and no access key or password is stored in the repo.

## What gets created (16 resources, region ap-south-1)

| File | Resources | Purpose |
|------|-----------|---------|
| `s3.tf` | bucket `chronosledger-lake-<account>`, public access block, AES256 encryption, owner-enforced | The lake: `bronze/ quarantine/ silver/ gold/ athena-results/` |
| `lifecycle.tf` | lifecycle rules | `bronze/` expires after **30 days**, Athena results after 7 days, stuck multipart uploads after 1 day |
| `sqs.tf` | queue, DLQ, queue policy, S3 notification | Every new object in `bronze/` → message in SQS; after **2** failed receives → DLQ (kept 14 days) |
| `iam.tf` | Lambda role + inline policy | Least privilege (see below) |
| `lambda.tf` | log group (7-day retention), Lambda, SQS event source mapping | Python 3.13 processor with the official AWS SDK for pandas layer |
| `glue_athena.tf` | Glue database, Athena workgroup | SQL serving; workgroup caps every query at **1 GB scanned** |
| `outputs.tf` | – | bucket name, upload target, queue URLs, names |

## Least-privilege IAM for the processor

| Allowed | On |
|---------|----|
| `s3:GetObject` | `bronze/*` only (it can never change raw data) |
| `s3:GetObject, PutObject, DeleteObject` | `silver/*`, `quarantine/*`, `gold/*` |
| `s3:ListBucket` | only with prefix `bronze/ silver/ quarantine/ gold/` |
| `sqs:ReceiveMessage, DeleteMessage, GetQueueAttributes, ChangeMessageVisibility` | its own queue only |
| `logs:CreateLogStream, PutLogEvents` | its own log group only |
| Glue table/partition actions | the `chronosledger` database only |

No `*` resources, no admin policy. The SQS queue policy only accepts messages from
*this* bucket in *this* account (`aws:SourceArn` + `aws:SourceAccount`).

## Reliability settings

- `ReportBatchItemFailures`: only the failing message is retried, not the whole batch.
- `visibility_timeout = 200 s` > Lambda timeout 180 s, so a message is not handed to a
  second Lambda while the first is still working on it.
- `maximum_concurrency = 2` and a 15 s batching window: one upload is usually handled
  in one call; parallel calls are safe because every write is an atomic overwrite.

## Deploy, demo, destroy

```bash
cd infra
terraform init
terraform plan          # review: 16 to add
terraform apply
terraform output upload_target      # s3://chronosledger-lake-<account>

cd ..
python -m ingestion.upload_batches --batch 1 --target s3://chronosledger-lake-<account>
# wait ~1 minute, then
python sql/run_query.py sql/01_reconciliation_status.sql

# DLQ demo
python -m ingestion.upload_batches --poison --target s3://chronosledger-lake-<account>
# after ~7 minutes (2 tries x 200 s visibility) the DLQ holds the message:
aws sqs get-queue-attributes --queue-url $(terraform -chdir=infra output -raw dlq_url) \
    --attribute-names ApproximateNumberOfMessages

# logs (Git Bash needs MSYS_NO_PATHCONV=1 for paths that start with /)
MSYS_NO_PATHCONV=1 aws logs tail /aws/lambda/chronosledger-processor --since 15m

terraform -chdir=infra destroy      # removes everything after the hackathon
```

## Cost

At this data size everything is inside the AWS free tier (Lambda, SQS, S3, Glue catalog,
CloudWatch with 3 custom metrics). Athena costs $5 per TB scanned; our queries scan
kilobytes, so each costs a fraction of a cent, and the workgroup refuses any query over 1 GB.
