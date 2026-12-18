"""Upload one batch into the bronze/ landing zone.

Target is either an S3 bucket (real cloud run) or a local folder (offline demo):

    python -m ingestion.upload_batches --batch 1 --target s3://<bucket>
    python -m ingestion.upload_batches --batch 1 --target ./lake
    python -m ingestion.upload_batches --poison --target s3://<bucket>   # DLQ demo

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


def upload_poison(target: str) -> str:
    """Drop a deliberately broken file into bronze/ to prove DLQ routing.

    The processor cannot parse it, the message is retried, and after the
    maximum receive count SQS moves it to the dead-letter queue. Other files
    keep flowing because only that one message fails.
    """
    key = "bronze/batch_id=99/orders/poison.csv"
    tmp = Path("poison.tmp")
    tmp.write_bytes(b"\x00\x01 this is not a csv ;;; \n<<<garbage>>>\n")
    try:
        upload_file(tmp, target, key)
    finally:
        tmp.unlink()
    print(json.dumps({"event": "poison_uploaded", "key": key}))
    return key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=int, choices=[1, 2])
    parser.add_argument("--poison", action="store_true", help="upload a malformed file for the DLQ demo")
    parser.add_argument("--target", default=os.environ.get("CHRONOS_LAKE", "./lake"),
                        help="s3://bucket or a local folder (default: $CHRONOS_LAKE or ./lake)")
    args = parser.parse_args()

    if args.poison:
        upload_poison(args.target)
        return
    if args.batch is None:
        parser.error("--batch is required unless --poison is used")

    started = time.time()
    keys = upload_batch(args.batch, args.target)
    print(json.dumps({"event": "batch_uploaded", "batch_id": args.batch, "files": len(keys),
                      "duration_ms": int((time.time() - started) * 1000)}))


if __name__ == "__main__":
    main()
