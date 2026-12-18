"""Structured JSON logs + CloudWatch metrics through the Embedded Metric Format.

Each log line is one JSON object, so CloudWatch Logs Insights can filter on
fields, e.g.  fields rows_quarantined | filter event = "file_processed".

emit_metrics() prints an EMF document; CloudWatch turns it into real metrics
(namespace ChronosLedger) with no extra API calls and no extra permissions.
No dimensions are used, so it stays at 3 custom metrics (inside the free tier).
"""
import json
import time


def log(event: str, level: str = "INFO", **fields) -> None:
    print(json.dumps({"level": level, "event": event, **fields}, default=str))


def emit_metrics(**metrics) -> None:
    names = {
        "rows_ingested": ("RowsIngested", "Count"),
        "rows_quarantined": ("RowsQuarantined", "Count"),
        "batch_duration_ms": ("BatchDuration", "Milliseconds"),
    }
    doc = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": "ChronosLedger",
                "Dimensions": [[]],
                "Metrics": [{"Name": names[k][0], "Unit": names[k][1]} for k in metrics if k in names],
            }],
        },
    }
    doc.update({names[k][0]: v for k, v in metrics.items() if k in names})
    print(json.dumps(doc))
