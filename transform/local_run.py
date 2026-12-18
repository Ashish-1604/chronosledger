"""Run the processor offline on files already in ./lake/bronze/.

It builds the same SQS/S3 event the cloud would send and calls the real
lambda_handler, so the code path is identical to AWS.

    python -m ingestion.upload_batches --batch 1 --target ./lake
    python -m transform.local_run --batch 1
"""
import argparse
import json
from pathlib import Path

from transform import lake
from transform.handler import lambda_handler


def fake_sqs_event(files: list) -> dict:
    records = []
    for i, path in enumerate(files):
        s3_event = {"Records": [{"s3": {"bucket": {"name": "local"}, "object": {"key": path}}}]}
        records.append({"messageId": f"local-{i}", "body": json.dumps(s3_event)})
    return {"Records": records}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, help="batch id folder under lake/bronze/")
    args = parser.parse_args()

    bronze = Path(lake.LAKE_ROOT) / "bronze" / f"batch_id={args.batch}"
    files = sorted(str(p.as_posix()) for p in bronze.rglob("*") if p.is_file())
    if not files:
        raise SystemExit(f"no files under {bronze}")

    # locally the "bucket" is the lake folder itself, so strip the s3:// prefix again
    import transform.handler as handler
    original = handler.uris_from_record
    handler.uris_from_record = lambda record: [
        u.replace("s3://local/", "") for u in original(record)
    ]
    result = lambda_handler(fake_sqs_event(files))
    handler.uris_from_record = original
    print(json.dumps({"failed_messages_would_go_to_dlq": result["batchItemFailures"]}))


if __name__ == "__main__":
    main()
