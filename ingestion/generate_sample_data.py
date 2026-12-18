"""Generate a small Olist-shaped sample dataset for offline practice.

The real dataset comes from Kaggle (olistbr/brazilian-ecommerce). When it is
not downloaded yet, this script writes the same 4 CSV files, with the same
column names, into data/raw/ so the whole pipeline can still be run and tested.

    python -m ingestion.generate_sample_data --orders 3000
"""
import argparse
import csv
import random
from datetime import datetime, timedelta

from ingestion.config import RAW_DIR, SOURCE_FILES

STATES = {
    "SP": ["sao paulo", "campinas", "santos"],
    "RJ": ["rio de janeiro", "niteroi"],
    "MG": ["belo horizonte", "uberlandia"],
    "RS": ["porto alegre"],
    "PR": ["curitiba", "londrina"],
    "SC": ["florianopolis"],
    "BA": ["salvador"],
    "DF": ["brasilia"],
}
PAYMENT_TYPES = ["credit_card", "boleto", "voucher", "debit_card"]
TS = "%Y-%m-%d %H:%M:%S"

COLUMNS = {
    "orders": [
        "order_id", "customer_id", "order_status", "order_purchase_timestamp",
        "order_approved_at", "order_delivered_carrier_date",
        "order_delivered_customer_date", "order_estimated_delivery_date",
    ],
    "order_items": [
        "order_id", "order_item_id", "product_id", "seller_id",
        "shipping_limit_date", "price", "freight_value",
    ],
    "payments": [
        "order_id", "payment_sequential", "payment_type",
        "payment_installments", "payment_value",
    ],
    "customers": [
        "customer_id", "customer_unique_id", "customer_zip_code_prefix",
        "customer_city", "customer_state",
    ],
}


def _hex_id(rng: random.Random) -> str:
    return f"{rng.getrandbits(128):032x}"


def generate(n_orders: int, seed: int) -> dict:
    rng = random.Random(seed)
    rows = {table: [] for table in COLUMNS}

    # ~80% as many people as orders -> some people are repeat buyers.
    people = []
    for _ in range(max(1, int(n_orders * 0.8))):
        state = rng.choice(list(STATES))
        people.append((_hex_id(rng), state, rng.choice(STATES[state]), f"{rng.randint(1000, 99999):05d}"))

    start = datetime(2017, 1, 1)
    span_seconds = int((datetime(2018, 8, 31) - start).total_seconds())

    for _ in range(n_orders):
        order_id = _hex_id(rng)
        customer_id = _hex_id(rng)  # new customer_id for every order (like Olist)
        unique_id, state, city, zip_code = rng.choice(people)
        purchase = start + timedelta(seconds=rng.randint(0, span_seconds))
        estimated = (purchase + timedelta(days=rng.randint(10, 30))).replace(hour=0, minute=0, second=0)

        roll = rng.random()
        status = "delivered" if roll < 0.96 else ("canceled" if roll < 0.98 else "shipped")
        approved = "" if status == "canceled" and rng.random() < 0.5 else (purchase + timedelta(hours=rng.randint(0, 48))).strftime(TS)
        carrier = delivered = ""
        if status in ("delivered", "shipped"):
            carrier = (purchase + timedelta(days=rng.randint(1, 3))).strftime(TS)
        if status == "delivered":
            delivered = (purchase + timedelta(days=rng.randint(3, 35), hours=rng.randint(0, 23))).strftime(TS)

        rows["orders"].append([order_id, customer_id, status, purchase.strftime(TS), approved, carrier, delivered, estimated.strftime(TS)])
        rows["customers"].append([customer_id, unique_id, zip_code, city, state])

        total = 0.0
        for item_no in range(1, rng.randint(1, 3) + 1):
            price = round(rng.uniform(10, 300), 2)
            freight = round(rng.uniform(5, 40), 2)
            total += price + freight
            shipping_limit = (purchase + timedelta(days=5)).strftime(TS)
            rows["order_items"].append([order_id, item_no, _hex_id(rng), _hex_id(rng), shipping_limit, f"{price:.2f}", f"{freight:.2f}"])

        total = round(total, 2)
        if rng.random() < 0.03:  # a few genuine amount mismatches
            total = round(total + rng.choice([-1, 1]) * rng.uniform(1, 20), 2)
        if rng.random() < 0.15 and total > 20:  # split: voucher + card
            voucher = round(rng.uniform(5, total / 2), 2)
            rows["payments"].append([order_id, 1, "voucher", 1, f"{voucher:.2f}"])
            rows["payments"].append([order_id, 2, "credit_card", rng.randint(1, 10), f"{total - voucher:.2f}"])
        else:
            ptype = rng.choice(PAYMENT_TYPES)
            installments = rng.randint(1, 10) if ptype == "credit_card" else 1
            rows["payments"].append([order_id, 1, ptype, installments, f"{total:.2f}"])

    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", type=int, default=3000, help="number of orders to generate")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    rows = generate(args.orders, args.seed)
    for table, data in rows.items():
        path = RAW_DIR / SOURCE_FILES[table]
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(COLUMNS[table])
            writer.writerows(data)
        print(f"wrote {len(data):>6} rows -> {path.relative_to(RAW_DIR.parent.parent)}")


if __name__ == "__main__":
    main()
