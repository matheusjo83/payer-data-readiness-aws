"""Does every file the DuckLake catalog points at exist on object storage? (0.8-111, D-125)

The case it is for: the connection to the catalog breaks after PostgreSQL has committed and before the answer
arrives. DuckLake takes that for a failed commit and deletes the new files; the catalog keeps pointing at them. Reads of
the rows then fail, but `count(*)` still answers, from the catalog's own numbers. An automatic retry repairs a table that
is written whole, and hides that anything happened; it does not repair changes that were appended, because the position
of the change capture went forward in the same transaction.

So a step that writes the lakehouse is checked before and after (step.py):

- after: a current file that is missing, or has another size, fails the step, whatever its own exit code;
- before: what was already missing is recorded, so a repair by a retry stays visible; and a step that appends changes does
  not start on change tables that lost files: it needs a new initial load (`pdr-step cdc-snapshot`).

Reported and never acted on: missing files of older versions of a table, and objects the catalog does not know (left by a
failed write, or written at this moment by another step). Nothing is ever deleted or repaired here.

PostgreSQL and the S3 API only, without DuckDB: the check does not depend on what it checks.

    python -m pdr_adapters.lakehouse_check [--footers]     from the step's own environment; exit 1 if something is missing
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys

from . import storage
from .common import ConfigError

# The steps that write the lakehouse, and those of them that append to what is there.
WRITERS = {"cdc-sync", "cdc-snapshot", "load-fhir", "load-pbm", "load-terminology", "dbt-build", "ingest", "changes",
           "dbt", "scale"}
APPENDERS = {"cdc-sync", "changes"}
CDC_TABLES = ("bronze.legacy_", "bronze._cdc_state")
LISTED = 20  # names given in a record; the counts are complete

FILES = """
    SELECT s.schema_name || '.' || t.table_name, f.kind, f.file_size_bytes, f.footer_size,
           f.end_snapshot IS NULL AND t.end_snapshot IS NULL AND s.end_snapshot IS NULL,
           f.path, f.path_is_relative, t.path, t.path_is_relative, s.path, s.path_is_relative
    FROM (SELECT 'data' AS kind, table_id, path, path_is_relative, file_size_bytes, footer_size, begin_snapshot, end_snapshot
          FROM ducklake_data_file
          UNION ALL
          SELECT 'delete', table_id, path, path_is_relative, file_size_bytes, footer_size, begin_snapshot, end_snapshot
          FROM ducklake_delete_file) f
    -- a table and its schema have one row per version: the one of when the file was written
    LEFT JOIN ducklake_table t ON t.table_id = f.table_id
         AND f.begin_snapshot >= t.begin_snapshot AND (t.end_snapshot IS NULL OR f.begin_snapshot < t.end_snapshot)
    LEFT JOIN ducklake_schema s ON s.schema_id = t.schema_id
         AND f.begin_snapshot >= s.begin_snapshot AND (s.end_snapshot IS NULL OR f.begin_snapshot < s.end_snapshot)
"""


def _key(bucket: str, prefix: str, parts: list[tuple[str | None, bool]]) -> str:
    """The object's key, from the file's path outwards to the first one that is not relative."""
    path = ""
    for part, relative in parts:
        if part is None:
            raise ConfigError("the catalog has a file without its table: not checked")
        path = part + path
        if not relative:
            if not path.startswith(f"s3://{bucket}/"):
                raise ConfigError("the catalog points at files outside the data path's bucket: not checked")
            return path.removeprefix(f"s3://{bucket}/")
    return prefix + path


def referenced(conn, bucket: str, prefix: str) -> list[dict] | None:
    """Every file of the catalog, or None if there is no DuckLake catalog yet."""
    if conn.execute("SELECT to_regclass('ducklake_data_file')").fetchone()[0] is None:
        return None
    return [{"table": table, "kind": kind, "size": size, "footer": footer, "current": current,
             "key": _key(bucket, prefix, [(f, f_rel), (t, t_rel), (s, s_rel)])}
            for table, kind, size, footer, current, f, f_rel, t, t_rel, s, s_rel in conn.execute(FILES).fetchall()]


def footer_ok(s3, bucket: str, f: dict) -> bool:
    """The end of the object is that of the Parquet file the catalog describes."""
    tail = s3.get_object(Bucket=bucket, Key=f["key"], Range="bytes=-8")["Body"].read()
    return tail[4:] == b"PAR1" and struct.unpack("<I", tail[:4])[0] == f["footer"]


def compare(refs: list[dict], objects: dict[str, int], prefix: str) -> dict:
    """Which references have no object of their size, by table. `objects`: key to size."""
    out: dict = {"files": sum(r["current"] for r in refs), "missing": {}, "wrong_size": {}, "missing_old_versions": 0}
    for r in refs:
        size = objects.get(r["key"])
        if size is None and not r["current"]:
            out["missing_old_versions"] += 1
        elif r["current"] and size != r["size"]:
            tables = out["missing" if size is None else "wrong_size"]
            tables[r["table"]] = tables.get(r["table"], 0) + 1
    known = {r["key"] for r in refs}
    unknown = sorted(k.removeprefix(prefix) for k in objects if k not in known)
    out["unreferenced_objects"] = len(unknown)
    if unknown:
        out["unreferenced"] = unknown[:LISTED]
    out["ok"] = not (out["missing"] or out["wrong_size"])
    return out


def inspect(dsn: str, data_path: str, s3=None, footers: bool = False) -> dict:
    """The catalog is read first: a file it names was written before, so it must already be listed."""
    try:
        import psycopg
    except ImportError as exc:
        raise ConfigError("psycopg is needed to check the lakehouse") from exc
    bucket, prefix = storage.s3_location(data_path)
    with psycopg.connect(dsn, connect_timeout=15, application_name="pdr-lakehouse-check") as conn:
        conn.read_only = True
        conn.execute("SET statement_timeout = '120s'")
        refs = referenced(conn, bucket, prefix)
    if refs is None:
        return {"ok": True, "catalog": "none yet"}
    s3 = s3 or storage.s3_client()
    objects = {o["Key"]: o["Size"] for o in storage._objects(s3, bucket, prefix)}
    out = compare(refs, objects, prefix)
    if footers:
        bad = [r["table"] for r in refs if r["current"] and objects.get(r["key"]) == r["size"] and not footer_ok(s3, bucket, r)]
        out["wrong_footer"] = sorted(set(bad))
        out["ok"] = out["ok"] and not bad
    return out


def applies(step: str, env) -> bool:
    return step in WRITERS and storage.is_remote(env.get("LAKEHOUSE_DATA_PATH", "")) and bool(env.get("LAKEHOUSE_CATALOG"))


def checked(env) -> dict:
    """The report, or why there is none. The service's own message is not echoed: it may name resources."""
    try:
        return inspect(env["LAKEHOUSE_CATALOG"], env["LAKEHOUSE_DATA_PATH"])
    except ConfigError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"not checked: {type(exc).__name__}"}


def damaged(report: dict) -> list[str]:
    return sorted({*report.get("missing", {}), *report.get("wrong_size", {})})


def refusal(step: str, before: dict) -> str:
    """Why this step may not start, or ""."""
    if step not in APPENDERS:
        return ""
    if before.get("error"):
        return f"the change tables could not be checked before appending to them ({before['error']})"
    lost = [t for t in damaged(before) if t.startswith(CDC_TABLES)]
    if lost:
        return (f"files of {', '.join(lost)} are missing on object storage, and the capture's position is already past them: "
                "applying more changes would not bring them back. Run cdc-snapshot (a new initial load)")
    return ""


def verdict(before: dict, after: dict) -> tuple[dict, str]:
    """(what the step's record says, why the step fails or "")."""
    record = {"before": before, "after": after, "repaired": sorted(set(damaged(before)) - set(damaged(after)))
              if not after.get("error") else []}
    if after.get("error"):
        return record, f"lakehouse {after['error']}"
    if not after["ok"]:
        return record, f"the catalog points at files that are missing or have another size: {', '.join(damaged(after))}"
    return record, ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--footers", action="store_true", help="also read the end of every current file (one request each)")
    a = ap.parse_args(argv)
    report = inspect(os.environ["LAKEHOUSE_CATALOG"], os.environ["LAKEHOUSE_DATA_PATH"], footers=a.footers)
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
