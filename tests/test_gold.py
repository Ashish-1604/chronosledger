import pandas as pd

from gold.kpis import build_state_monthly_kpis
from gold.reconcile import build_fact

TS = pd.Timestamp


def orders():
    return pd.DataFrame({
        "order_id": ["A", "B", "C"],
        "customer_id": ["c1", "c2", "c3"],
        "order_status": ["delivered", "delivered", "shipped"],
        "order_purchase_timestamp": [TS("2018-01-05 10:00"), TS("2018-01-06 10:00"), TS("2018-02-01 10:00")],
        "order_approved_at": [pd.NaT] * 3,
        "order_delivered_customer_date": [TS("2018-01-20 15:00"), TS("2018-01-10 09:00"), pd.NaT],
        "order_estimated_delivery_date": [TS("2018-01-15"), TS("2018-01-12"), TS("2018-02-20")],
    })


def customers():
    return pd.DataFrame({"customer_id": ["c1", "c2", "c3"], "customer_unique_id": ["u1", "u1", "u2"],
                         "customer_city": ["x", "x", "y"], "customer_state": ["SP", "SP", "RJ"]})


def items():
    # A has 2 items (30 + 10), B one item (50), C one item (20)
    return pd.DataFrame({"order_id": ["A", "A", "B", "C"], "order_item_id": [1, 2, 1, 1],
                         "price": [25.0, 8.0, 45.0, 18.0], "freight_value": [5.0, 2.0, 5.0, 2.0]})


def payments(include_b=True):
    rows = [("A", 1, 20.0), ("A", 2, 20.0), ("C", 1, 25.0), ("ZZZ", 1, 9.99)]
    if include_b:
        rows.append(("B", 1, 50.0))
    return pd.DataFrame(rows, columns=["order_id", "payment_sequential", "payment_value"])


def statuses(fact):
    return dict(zip(fact["order_id"], fact["reconciliation_status"]))


def test_statuses_and_no_double_counting():
    fact = build_fact(orders(), items(), payments(), customers())
    s = statuses(fact)
    assert s == {"A": "MATCHED", "B": "MATCHED", "C": "AMOUNT_MISMATCH", "ZZZ": "ORPHAN_PAYMENT"}
    a = fact.set_index("order_id").loc["A"]
    # 2 items x 2 payments must NOT become 4 rows / 80.0
    assert a["expected_total"] == 40.0 and a["paid_total"] == 40.0
    assert len(fact) == 4


def test_unpaid_pending_turns_matched_after_late_payment():
    before = statuses(build_fact(orders(), items(), payments(include_b=False), customers()))
    after = statuses(build_fact(orders(), items(), payments(include_b=True), customers()))
    assert before["B"] == "UNPAID_PENDING"
    assert after["B"] == "MATCHED"


def test_delivery_sla_null_when_not_delivered():
    fact = build_fact(orders(), items(), payments(), customers()).set_index("order_id")
    assert bool(fact.loc["A", "is_late_delivery"]) is True
    assert fact.loc["A", "delivery_delay_days"] > 5
    assert bool(fact.loc["B", "is_late_delivery"]) is False
    assert pd.isna(fact.loc["C", "is_late_delivery"]) and pd.isna(fact.loc["C", "delivery_delay_days"])


def test_kpis_per_state_and_month():
    kpis = build_state_monthly_kpis(build_fact(orders(), items(), payments(), customers()))
    sp = kpis[(kpis.customer_state == "SP") & (kpis.purchase_month == 1)].iloc[0]
    assert sp["total_orders"] == 2
    assert sp["unique_customers"] == 1          # same person, two customer_ids
    assert sp["gmv_expected_total"] == 90.0
    assert sp["late_delivery_rate_pct"] == 50.0
    assert "UNKNOWN" not in set(kpis.customer_state)  # orphans excluded
