"""Upload one batch into the bronze/ landing zone.

Target is either an S3 bucket (real cloud run) or a local folder (offline demo):

    python -m ingestion.upload_batches --batch 1 --target s3://<bucket>
    python -m ingestion.upload_batches --batch 1 --target ./lake

Uploading to S3 is what starts the pipeline: S3 sends an event to SQS for
every new object under bronze/, and SQS triggers the processor Lambda.

Credentials come from the normal AWS CLI profile / environment, never from code.
"""
import argparse
import json
import os
import shutil
import time
from pathlib import Path

from ingestion.config import UPLOAD_ORDER, bronze_key, local_batch_file


def upload_file(local_path: Path, target: str, key: str) -> None:
    if target.startswith("s3://"):
        import boto3  # imported here so local runs do not need boto3

        bucket = target[len("s3://"):].split("/")[0]
        boto3.client("s3").upload_file(str(local_path), bucket, key)
    else:
        dest = Path(target) / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local_path, dest)


def upload_batch(batch_id: int, target: str) -> list:
    uploaded = []
    for table in UPLOAD_ORDER:
        path = local_batch_file(batch_id, table)
        if not path.exists():
            raise FileNotFoundError(f"{path} not found - run `python -m ingestion.split_batches` first")
        key = bronze_key(batch_id, table)
        upload_file(path, target, key)
        uploaded.append(key)
        print(json.dumps({"event": "uploaded", "batch_id": batch_id, "table": table,
                          "bytes": path.stat().st_size, "key": key}))
    return uploaded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=int, required=True, choices=[1, 2])
    parser.add_argument("--target", default=os.environ.get("CHRONOS_LAKE", "./lake"),
                        help="s3://bucket or a local folder (default: $CHRONOS_LAKE or ./lake)")
    args = parser.parse_args()

    started = time.time()
    keys = upload_batch(args.batch, args.target)
    print(json.dumps({"event": "batch_uploaded", "batch_id": args.batch, "files": len(keys),
                      "duration_ms": int((time.time() - started) * 1000)}))


if __name__ == "__main__":
    main()
