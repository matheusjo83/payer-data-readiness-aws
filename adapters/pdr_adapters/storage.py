"""The lakehouse data path on object storage: measure and clear an s3:// prefix.

Upstream v3.5.0 measures the lakehouse (scale_benchmark.sizes) and resets it by walking and
deleting the local data/lakehouse/ directory; on S3 it would report 0 MB and leave old files.
These functions do the same on the prefix of LAKEHOUSE_DATA_PATH. boto3 is imported lazily.
"""

from __future__ import annotations

import os
from urllib.parse import urlparse

from .common import ConfigError

MB = 2 ** 20


def is_remote(data_path: str) -> bool:
    return "://" in data_path


def s3_location(data_path: str) -> tuple[str, str]:
    """Bucket and prefix (ending in '/') of an s3:// data path; refuses a whole bucket."""
    url = urlparse(data_path)
    if url.scheme != "s3":
        raise ConfigError(f"data path scheme {url.scheme!r} not supported on this platform")
    prefix = url.path.lstrip("/")
    if not url.netloc or not prefix.strip("/"):
        raise ConfigError("the data path needs a prefix: a whole bucket is never measured or cleared")
    return url.netloc, prefix.rstrip("/") + "/"


def s3_client():
    try:
        import boto3
    except ImportError as exc:
        raise ConfigError("boto3 is needed for an s3:// data path") from exc
    endpoint = os.environ.get("LAKEHOUSE_S3_ENDPOINT")
    return boto3.client("s3", endpoint_url=f"http://{endpoint}" if endpoint else None)


def _objects(s3, bucket: str, prefix: str):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        yield from page.get("Contents", [])


def measure(data_path: str) -> dict:
    """Parquet size and file count under the prefix, as upstream's sizes() counts them locally
    (files ending in .parquet), plus every object."""
    bucket, prefix = s3_location(data_path)
    parquet = files = total = count = 0
    for o in _objects(s3_client(), bucket, prefix):
        count += 1
        total += o["Size"]
        if o["Key"].endswith(".parquet"):
            files += 1
            parquet += o["Size"]
    return {"lakehouse_parquet_mb": round(parquet / MB, 1), "lakehouse_parquet_files": files,
            "objects": count, "objects_mb": round(total / MB, 1)}


def clear(data_path: str) -> int:
    """Delete every object under the prefix; returns how many."""
    from .reset import ResetError

    bucket, prefix = s3_location(data_path)
    s3 = s3_client()
    deleted = 0
    batch: list[dict] = []

    def flush():
        nonlocal deleted, batch
        if batch:
            out = s3.delete_objects(Bucket=bucket, Delete={"Objects": batch, "Quiet": True})
            if out.get("Errors"):
                raise ResetError(f"could not delete {len(out['Errors'])} object(s) under {data_path}")
            deleted += len(batch)
            batch = []

    for o in list(_objects(s3, bucket, prefix)):
        batch.append({"Key": o["Key"]})
        if len(batch) == 1000:  # the DeleteObjects limit
            flush()
    flush()
    return deleted
