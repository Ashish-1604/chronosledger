import json

import pandas as pd
import pytest

from transform import lake
from transform.handler import lambda_handler
from transform.silver import merge_into_silver
from transform.validate import SchemaError, validate


def payments(rows):
    return pd.DataFrame(rows, columns=["order_id", "payment_sequential", "payment_type",
                                       "payment_installments", "payment_value"])


def test_invalid_rows_get_error_reason_and_are_not_dropped():
    raw = payments([
        ["o1", "1", "boleto", "1", "10.50"],   # good
        ["", "1", "boleto", "1", "10.00"],     # missing key
        ["o2", "1", "boleto", "1", "0"],       # payment_value <= 0
        ["", "1", "boleto", "1", "-5"],        # two problems at once
    ])
    valid, invalid = validate("payments", raw)
    assert len(valid) + len(invalid) == len(raw)
    assert list(valid["order_id"]) == ["o1"]
    assert list(invalid["error_reason"]) == [
        "MISSING_ORDER_ID",
        "NON_POSITIVE_PAYMENT_VALUE",
        "MISSING_ORDER_ID;NON_POSITIVE_PAYMENT_VALUE",
    ]


def test_bad_timestamp_is_quarantined():
    raw = pd.DataFrame([{
        "order_id": "o1", "customer_id": "c1", "order_status": "delivered",
        "order_purchase_timestamp": "2018-02-30 25:61:00", "order_approved_at": "",
        "order_delivered_customer_date": "", "order_estimated_delivery_date": "",
    }])
    valid, invalid = validate("orders", raw)
    assert valid.empty
    assert invalid["error_reason"][0] == "INVALID_ORDER_PURCHASE_TIMESTAMP"


def test_missing_columns_raise_schema_error():
    with pytest.raises(SchemaError):
        validate("orders", pd.DataFrame({"foo": ["bar"]}))


def test_replaying_a_batch_does_not_inflate_silver(tmp_path, monkeypatch):
    monkeypatch.setattr(lake, "LAKE_ROOT", str(tmp_path))
    valid, _ = validate("payments", payments([["o1", "1", "boleto", "1", "10"],
                                              ["o1", "2", "voucher", "1", "5"]]))
    merge_into_silver("payments", valid)
    stats = merge_into_silver("payments", valid)  # same rows again
    silver = lake.read_table("silver", "payments")
    assert stats["silver_rows"] == 2
    assert silver["payment_value"].sum() == 15


def test_poison_message_is_reported_as_batch_item_failure():
    event = {"Records": [{"messageId": "m1", "body": "not json"}]}
    assert lambda_handler(event) == {"batchItemFailures": [{"itemIdentifier": "m1"}]}


def test_s3_test_event_is_ignored():
    event = {"Records": [{"messageId": "m1", "body": json.dumps({"Event": "s3:TestEvent"})}]}
    assert lambda_handler(event) == {"batchItemFailures": []}
