"""AWS Lambda entry point: S3 (bronze/) -> SQS -> this function.

Each SQS message carries one S3 "ObjectCreated" event. A message that cannot
be processed is reported back as a batch item failure: SQS retries only that
message, and after maxReceiveCount moves it to the dead-letter queue. The
other files in the same batch are still processed, so one poison file never
stalls the pipeline.
"""
import json
from urllib.parse import unquote_plus

from gold.build import rebuild_gold
from transform.logs import log
from transform.processor import process_object, sort_key


def uris_from_record(record: dict) -> list:
    body = json.loads(record["body"])
    if body.get("Event") == "s3:TestEvent":  # sent once when the notification is created
        return []
    return [
        f"s3://{r['s3']['bucket']['name']}/{unquote_plus(r['s3']['object']['key'])}"
        for r in body.get("Records", [])
    ]


def lambda_handler(event, context=None):
    work, failures = [], []
    for record in event.get("Records", []):
        try:
            for uri in uris_from_record(record):
                work.append((uri, record["messageId"]))
        except Exception as exc:
            log("bad_message", level="ERROR", message_id=record.get("messageId"), error=str(exc))
            failures.append(record["messageId"])

    processed = []
    for uri, message_id in sorted(work, key=lambda w: sort_key(w[0])):
        if message_id in failures:
            continue
        try:
            processed.append(process_object(uri))
        except Exception as exc:
            log("file_failed", level="ERROR", source=uri, message_id=message_id,
                error_type=type(exc).__name__, error=str(exc))
            failures.append(message_id)

    if processed:
        # If this raises, the whole batch is retried; that is safe because
        # every step above is idempotent.
        rebuild_gold()

    log("invocation_done", files_processed=len(processed), messages_failed=len(failures))
    return {"batchItemFailures": [{"itemIdentifier": m} for m in dict.fromkeys(failures)]}
