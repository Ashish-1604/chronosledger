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


def _glue_name(layer: str, table: str) -> str:
    return table if layer == "gold" else f"{layer}_{table}"


def _write(df: pd.DataFrame, layer: str, table: str, partition_cols: list, replace_all: bool) -> None:
    """Write exactly one file per partition with a FIXED name (part-0.parquet).

    Fixed names make every write an overwrite of the same objects, and a single
    S3 PUT is atomic. So readers never see a half-written table, and two Lambdas
    writing the same table at once cannot leave duplicate files behind (last
    writer wins with identical content). With replace_all, partitions that no
    longer exist in df are deleted afterwards.
    """
    path = table_path(layer, table)
    written, partitions = [], {}
    for values, part in df.groupby(partition_cols):
        values = values if isinstance(values, tuple) else (values,)
        folder = path + "/".join(f"{c}={v}" for c, v in zip(partition_cols, values)) + "/"
        key = folder + "part-0.parquet"
        data = part.drop(columns=partition_cols)
        if is_s3():
            import awswrangler as wr
            wr.s3.to_parquet(data, key, index=False)
        else:
            Path(folder).mkdir(parents=True, exist_ok=True)
            data.to_parquet(key, index=False)
        written.append(key)
        partitions[folder] = [str(v) for v in values]

    if is_s3():
        import awswrangler as wr
        if replace_all:
            stale = [k for k in wr.s3.list_objects(path) if k not in written]
            if stale:
                wr.s3.delete_objects(stale)
        if GLUE_DATABASE:
            _register_in_glue(df, layer, table, partition_cols, partitions)
    elif replace_all:
        keep = {str(Path(k).resolve()) for k in written}
        for f in Path(path).rglob("*.parquet"):
            if str(f.resolve()) not in keep:
                f.unlink()


def _register_in_glue(df, layer, table, partition_cols, partitions) -> None:
    """Create the Athena table once, then add any new partitions."""
    import awswrangler as wr
    name = _glue_name(layer, table)
    if not wr.catalog.does_table_exist(database=GLUE_DATABASE, table=name):
        columns, partition_types = wr.catalog.extract_athena_types(
            df, index=False, partition_cols=partition_cols)
        wr.catalog.create_parquet_table(
            database=GLUE_DATABASE, table=name, path=table_path(layer, table),
            columns_types=columns, partitions_types=partition_types)
    wr.catalog.add_parquet_partitions(
        database=GLUE_DATABASE, table=name, partitions_values=partitions)


def write_table(df: pd.DataFrame, layer: str, table: str, partition_cols: list) -> None:
    """Replace a whole parquet table partitioned by `partition_cols`."""
    _write(df, layer, table, partition_cols, replace_all=True)


def write_partition(df: pd.DataFrame, layer: str, table: str, partition_col: str) -> None:
    """Replace only the partitions present in df (quarantine, one per batch)."""
    _write(df, layer, table, [partition_col], replace_all=False)
