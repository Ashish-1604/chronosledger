"""Run an Athena query from a .sql file and print rows + bytes scanned.

    python sql/run_query.py sql/01_reconciliation_status.sql
    python sql/run_query.py sql/03_partition_pruning.sql      # runs (a) and (b)

Files with several statements (separated by ';') run one by one, so the
partition-pruning demo prints the bytes scanned for both queries side by side.
Uses the AWS CLI profile; workgroup from $ATHENA_WORKGROUP (default chronosledger-wg).
"""
import os
import sys
import time

import boto3

WORKGROUP = os.environ.get("ATHENA_WORKGROUP", "chronosledger-wg")
athena = boto3.client("athena", region_name=os.environ.get("AWS_REGION", "ap-south-1"))


def statements(text: str) -> list:
    lines = [l for l in text.splitlines() if not l.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def run(sql: str) -> None:
    qid = athena.start_query_execution(QueryString=sql, WorkGroup=WORKGROUP)["QueryExecutionId"]
    while True:
        info = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = info["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(1)
    if state != "SUCCEEDED":
        print(f"{state}: {info['Status'].get('StateChangeReason')}")
        return
    rows = athena.get_query_results(QueryExecutionId=qid, MaxResults=25)["ResultSet"]["Rows"]
    for row in rows:
        print(" | ".join(c.get("VarCharValue", "NULL") for c in row["Data"]))
    stats = info["Statistics"]
    print(f"-- data scanned: {stats.get('DataScannedInBytes', 0):,} bytes, "
          f"time: {stats.get('TotalExecutionTimeInMillis', 0)} ms\n")


if __name__ == "__main__":
    for statement in statements(open(sys.argv[1], encoding="utf-8").read()):
        print(statement.splitlines()[0][:80] + " ...")
        run(statement)
