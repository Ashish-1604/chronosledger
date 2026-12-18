"""Tiny storage layer so the same code runs on S3 (Lambda) and on a laptop.

LAKE_ROOT=s3://bucket  -> uses awswrangler (AWS SDK for pandas) and registers
                          every table in the Glue Data Catalog for Athena.
LAKE_ROOT=./lake       -> plain pandas + pyarrow on the local disk.

Every write replaces the whole table. Writing the same data twice therefore
gives the same result, which is what makes the pipeline idempotent.
"""
import os
import shutil
from pathlib import Path

import pandas as pd

LAKE_ROOT = os.environ.get("LAKE_ROOT", "./lake").rstrip("/")
GLUE_DATABASE = os.environ.get("GLUE_DATABASE")  # only used on S3


def is_s3() -> bool:
    return LAKE_ROOT.startswith("s3://")


def table_path(layer: str, table: str) -> str:
    return f"{LAKE_ROOT}/{layer}/{table}/"


def read_csv(uri: str) -> pd.DataFrame:
    """Read a bronze CSV as text. Types are checked later by the validator."""
    kwargs = dict(dtype=str, keep_default_na=False)
    if uri.startswith("s3://"):
        import awswrangler as wr
        return wr.s3.read_csv(uri, **kwargs)
    return pd.read_csv(uri, **kwargs)


def read_table(layer: str, table: str, drop: tuple = ()) -> pd.DataFrame:
    """Read a whole parquet table; empty DataFrame if it does not exist yet.

    `drop` removes partition columns (they come back as categories and are
    recomputed on every write anyway).
    """
    path = table_path(layer, table)
    if is_s3():
        import awswrangler as wr
        try:
            df = wr.s3.read_parquet(path, dataset=True)
        except wr.exceptions.NoFilesFound:
            return pd.DataFrame()
    else:
        if not Path(path).exists():
            return pd.DataFrame()
        df = pd.read_parquet(path)
    return df.drop(columns=[c for c in drop if c in df.columns])


def write_table(df: pd.DataFrame, layer: str, table: str, partition_cols: list) -> None:
    """Overwrite a parquet table partitioned by `partition_cols`."""
    path = table_path(layer, table)
    if is_s3():
        import awswrangler as wr
        # Write-new-then-delete-old instead of delete-then-write: a reader in a
        # concurrent Lambda never sees an empty or half-written table. In the
        # short moment where old and new files both exist, readers de-duplicate
        # on the natural key, so the result is still correct.
        old_files = wr.s3.list_objects(path)
        wr.s3.to_parquet(
            df, path, dataset=True, mode="append", partition_cols=partition_cols,
            database=GLUE_DATABASE, table=f"{layer}_{table}" if layer != "gold" else table,
        )
        if old_files:
            wr.s3.delete_objects(old_files)
    else:
        shutil.rmtree(path, ignore_errors=True)
        df.to_parquet(path, partition_cols=partition_cols, index=False)


def write_partition(df: pd.DataFrame, layer: str, table: str, partition_col: str) -> None:
    """Overwrite only the partitions present in df (used for quarantine per batch)."""
    path = table_path(layer, table)
    if is_s3():
        import awswrangler as wr
        wr.s3.to_parquet(
            df, path, dataset=True, mode="overwrite_partitions", partition_cols=[partition_col],
            database=GLUE_DATABASE, table=f"{layer}_{table}",
        )
    else:
        for value, part in df.groupby(partition_col):
            out = Path(path) / f"{partition_col}={value}"
            shutil.rmtree(out, ignore_errors=True)
            out.mkdir(parents=True)
            part.drop(columns=[partition_col]).to_parquet(out / "part-0.parquet", index=False)
