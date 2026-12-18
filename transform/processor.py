"""Process one bronze file: read -> validate -> quarantine bad rows -> upsert silver."""
import re
import time

from transform import lake
from transform.logs import log, emit_metrics
from transform.silver import merge_into_silver, write_quarantine
from transform.validate import SchemaError, validate

# bronze/batch_id=<N>/<table>/<file>
KEY_PATTERN = re.compile(r"bronze/batch_id=(?P<batch>[^/]+)/(?P<table>[^/]+)/[^/]+$")

# Parents first: orders give the partition (year/month) to the other tables.
TABLE_ORDER = {"orders": 0, "customers": 1, "order_items": 2, "payments": 3}


def parse_key(uri: str):
    """Return (table, batch_id) from an object key, or raise SchemaError."""
    match = KEY_PATTERN.search(uri.replace("\\", "/"))
    if not match:
        raise SchemaError(f"unexpected object key: {uri}")
    return match["table"], match["batch"]


def sort_key(uri: str) -> int:
    try:
        return TABLE_ORDER.get(parse_key(uri)[0], 99)
    except SchemaError:
        return 99


def process_object(uri: str) -> dict:
    """Process one file. Raises on an unusable file so the message goes to the DLQ."""
    started = time.time()
    table, batch_id = parse_key(uri)
    try:
        raw = lake.read_csv(uri)
    except Exception as exc:  # binary garbage, encoding errors, empty file...
        raise SchemaError(f"cannot read {uri}: {exc}") from exc

    valid, invalid = validate(table, raw)
    quarantined = write_quarantine(table, invalid, batch_id, uri)
    silver = merge_into_silver(table, valid)

    stats = {
        "table": table,
        "batch_id": batch_id,
        "source": uri,
        "rows_ingested": len(raw),
        "rows_valid": len(valid),
        "rows_quarantined": quarantined,
        **silver,
        "duration_ms": int((time.time() - started) * 1000),
    }
    log("file_processed", **stats)
    emit_metrics(rows_ingested=len(raw), rows_quarantined=quarantined,
                 batch_duration_ms=stats["duration_ms"])
    return stats
