#!/usr/bin/env python3
"""Evidence of one equivalence run (0.3-09): what compare.py needs, taken from either side.

    fingerprint   the generated dataset before ingestion: SHA-256 of every Synthea and PBM file,
                  and each legacy table's row count and an order-independent digest of its rows
                  (LEGACY_PG_DSN, else upstream's default). Both runs must match before any
                  other result is compared (design §4).
    after-scale   scale suite, after upstream's benchmark (D-48, D-49): adds to fingerprint.json an
                  "exact" section, the initial dataset's fingerprint upstream records in its
                  evidence package, the change batch's parameters, and the legacy tables after the
                  batch was applied; writes memory.json (the process peak, the container's limit and
                  DuckDB's memory_limit, apart: adapters/pdr_adapters/memory.py)
    export        every gold table and view of the lakehouse as Parquet (upstream's own
                  ingestion/lakehouse.py, so local and S3 data paths both work), row counts of
                  every schema, and copies of upstream's reports (the files its CI uploads).

    python tools/equivalence/snapshot.py export --upstream .build/upstream --out .build/eq/adapted
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.security.sanitize import Sanitizer

DEFAULT_LEGACY = "host=localhost port=5433 dbname=payer_legacy user=legacy password=legacy"
# Upstream v3.5.0 .github/workflows/ci.yml, "Upload reports" and "Upload quality snapshot".
REPORTS = [
    "data/sof_conformance.json", "data/slot_drill.json", "data/fhir_publish.json", "data/fhir_publish_provider.json",
    "data/fhir_api.json", "data/fhir_provider_api.json", "data/fhir_security.json", "data/fhir_prior_auth.json", "data/fhir_failure.json",
    "data/cdc_reconcile.json", "data/fhir_publish_check.json", "data/traceability.json",
    # v3.10.0 (Phase 12): the checks before each publication, the contract against the HL7 packages, the HAPI audits
    "data/fhir_reference_profiles.json",
    *[f"data/{d}fhir_reference_{kind}_{server}.json" for server in ("patient-access", "provider-access")
      for d, kind in (("", "integrity"), ("fhir_reference_audit/initial/", "audit"), ("fhir_reference_audit/incremental/", "audit"))],
    "data/scale/summary.json", "data/scale/check.json", "data/quality_snapshot.json", "data/quality_check.json", "data/dbt_run_results.json",
    *[f"data/fhir_validation_{m}/summary.json" for m in
      ("carin-bb", "pdex", "provider-access", "payer-to-payer", "prior-auth")],
]


# Why a step failed, not what it produced: kept under diagnostics/, which compare.py never reads (0.8-99).
FHIR_CONTAINERS = ("payer-fhir-gateway", "payer-fhir-gateway-patient", "payer-fhir-gateway-expiry",
                   "payer-fhir-server", "payer-fhir-server-provider")


# The shared sanitizer removes tokens, keys and AWS identifiers. Service logs may also carry a password: in a
# DSN, a variable, JSON or a Basic header. Only the value goes, so the line still says what failed.
CREDENTIAL = re.compile(
    r"""((?:passw(?:or)?d|pwd|secret|client_assertion|(?:access|refresh|id)_token|api_?key)[\w.]*[\\"']*\s*[=:]\s*[\\"']*"""
    r"""|authorization[\\"']*\s*[=:]\s*[\\"']*basic\s+)([^\s"'\\&,;}]+)"""
    r"""|(://[^\s:/@]+:)[^\s/@]+(?=@)""", re.IGNORECASE)


def sanitized(text: str, clean: Sanitizer) -> str:
    return CREDENTIAL.sub(lambda m: f"{m[1] or m[3]}<credential>", clean.text(text))


def keep_diagnostics(upstream: Path, out: Path) -> list[str]:
    """The FHIR validator's logs and the FHIR containers' logs, sanitized before they are written.
    A missing one is no error: this never changes the outcome of a run."""
    clean = Sanitizer()
    dest = out / "diagnostics"
    dest.mkdir(parents=True, exist_ok=True)
    kept = []
    for src in sorted(upstream.glob("data/fhir_validation_*/validator.log")):
        (dest / f"{src.parent.name}.validator.log").write_text(sanitized(src.read_text(errors="replace"), clean))
        kept.append(f"{src.parent.name}.validator.log")
    for name in FHIR_CONTAINERS:
        try:
            proc = subprocess.run(["docker", "logs", "--timestamps", name], capture_output=True, text=True,
                                  errors="replace", timeout=60)
        except (OSError, subprocess.SubprocessError):
            continue
        if proc.returncode == 0:
            (dest / f"{name}.log").write_text(sanitized(proc.stdout + proc.stderr, clean))
            kept.append(f"{name}.log")
    (dest / "sanitize.json").write_text(json.dumps(clean.report(), indent=2) + "\n")
    return kept


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sorted_lines_sha256(path: Path) -> str:
    h = hashlib.sha256()
    for line in sorted(path.read_bytes().splitlines()):
        h.update(line + b"\n")
    return "sorted-lines:" + h.hexdigest()


def canonical_parameters_sha256(path: Path) -> str:
    doc = json.loads(path.read_text())
    doc["parameter"] = sorted(doc.get("parameter", []), key=lambda x: json.dumps(x, sort_keys=True))
    return "sorted-parameters:" + hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()


# Not generated data: the gateway's own state, created when it starts with the time it started.
# Gateway state, not the dataset: PAS notifications (v3.5.0), export jobs and consent revocations
# (v3.7.0 items 9.1, 9.2), the authorization server's keys, clients, grants and tokens and the
# access audit (v3.8.0 items 10.1, 10.2; A-60, D-68: checked apart by state_checks()).
NOT_DATASET_SCHEMAS = ("pas_notify", "bulk_export", "p2p_consent", "smart_auth", "access_audit")
# Upstream security_check.py's pattern of a token (a JWT) in text.
JWT_PATTERN = r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"


def fingerprint(upstream: Path, out: Path, files_only: bool = False) -> dict:
    files = {}
    for sub in ("data/synthea/fhir", "data/pbm"):
        for p in sorted((upstream / sub).rglob("*")):
            if p.is_file():
                # Synthea writes NDJSON from several threads: same lines, run-dependent order
                # (measured). Those files are digested as sorted lines.
                # Its bulk-import manifest (parameters.json) lists those files in write order too.
                files[p.relative_to(upstream).as_posix()] = (
                    sorted_lines_sha256(p) if p.suffix == ".ndjson"
                    else canonical_parameters_sha256(p) if p.name == "parameters.json" else sha256(p))
    tables = {}
    if not files_only:
        tables = legacy_tables()
    doc = {"files": files, "legacy_tables": tables if not files_only else "not taken (scale suite)"}
    doc["digest"] = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
    (out / "fingerprint.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    print(f"fingerprint {doc['digest']} ({len(files)} files, {len(tables)} legacy tables)")
    return doc


def legacy_tables() -> dict:
    import psycopg

    tables = {}
    with psycopg.connect(os.environ.get("LEGACY_PG_DSN", DEFAULT_LEGACY)) as con:
        names = con.execute("SELECT table_schema, table_name FROM information_schema.tables "
                            "WHERE table_type = 'BASE TABLE' AND table_schema NOT IN ('pg_catalog', 'information_schema') "
                            f"AND table_schema NOT IN ({', '.join(repr(x) for x in NOT_DATASET_SCHEMAS)}) "
                            "ORDER BY 1, 2").fetchall()
        for schema, name in names:
            q = f'"{schema}"."{name}"'
            count, digest = con.execute(
                f"SELECT count(*), md5(coalesce(string_agg(md5(t::text), '' ORDER BY md5(t::text)), '')) FROM {q} t").fetchone()
            tables[f"{schema}.{name}"] = {"rows": count, "digest": digest}
    return tables


def export_jobs() -> dict:
    """The gateway's export jobs (legacy database, schema bulk_export, v3.7.0 item 9.1), in the
    order they were accepted: how long each waited between accepted and its runner's claim, and
    how long it ran. Diagnostic only, not compared: it measures the race behind provider_api_check's
    state_at_kill (read right after the POST, while the runner claims the job). A job run again
    after a restart keeps only its last claim."""
    import psycopg

    try:
        with psycopg.connect(os.environ.get("LEGACY_PG_DSN", DEFAULT_LEGACY)) as con:
            rows = con.execute(
                "SELECT kind, state, attempts, "
                "round(extract(epoch FROM started_at - accepted_at) * 1000), "
                "round(extract(epoch FROM ended_at - started_at) * 1000) "
                "FROM bulk_export.job ORDER BY accepted_at").fetchall()
    except Exception as exc:  # noqa: BLE001 - diagnostic only, recorded
        return {"error": f"{type(exc).__name__}: {exc}"}
    jobs = [{"kind": k, "state": st, "attempts": a, "claim_ms": c, "run_ms": r} for k, st, a, c, r in rows]
    claims = sorted(j["claim_ms"] for j in jobs if j["claim_ms"] is not None and j["attempts"] == 1)
    return {"jobs": jobs, "claim_ms_single_run": {
        "n": len(claims), "min": claims[0] if claims else None,
        "median": claims[len(claims) // 2] if claims else None, "max": claims[-1] if claims else None}}


def state_checks() -> dict:
    """Functional checks of the two state schemas left out of the digests (A-60, D-68), the same on
    every side of a correct run: facts, never contents. No key material, token or audit row is
    read out; private keys are only counted and checked to be PEM.

      smart_auth    signing keys (two after upstream's rotation check), exactly one active, every
                    private key a PEM private key, registered clients, refresh tokens stored as
                    SHA-256 digests (never the token), access tokens with a jti
      access_audit  rows written, the APIs audited, no token in any row, every request a client
                    was identified on carries the token's jti
    """
    import psycopg

    out: dict = {}
    try:
        with psycopg.connect(os.environ.get("LEGACY_PG_DSN", DEFAULT_LEGACY)) as con:
            def one(sql, *args):
                return con.execute(sql, args or None).fetchone()[0]

            out["smart_auth"] = {
                "signing_keys_at_least_two": one("SELECT count(*) >= 2 FROM smart_auth.signing_key"),
                "one_active_signing_key": one("SELECT count(*) = 1 FROM smart_auth.signing_key WHERE retired IS NULL"),
                "private_keys_are_pem": one("SELECT bool_and(private_pem LIKE '-----BEGIN %PRIVATE KEY-----%') "
                                            "FROM smart_auth.signing_key"),
                "clients": one("SELECT count(*) FROM smart_auth.client"),
                "refresh_tokens_stored_as_digests": one(
                    "SELECT coalesce(bool_and(token_hash ~ '^[0-9a-f]{64}$'), true) FROM smart_auth.refresh_token"),
                "access_tokens_have_jti": one(
                    "SELECT count(*) > 0 AND bool_and(jti <> '') FROM smart_auth.access_token"),
            }
            out["access_audit"] = {
                "rows_written": one("SELECT count(*) > 0 FROM access_audit.request"),
                "apis": [r[0] for r in con.execute("SELECT DISTINCT api FROM access_audit.request ORDER BY 1")],
                "no_token_in_rows": one("SELECT NOT EXISTS (SELECT 1 FROM access_audit.request r "
                                        "WHERE CAST(row_to_json(r) AS text) ~ %s)", JWT_PATTERN),
                "identified_requests_carry_jti": one(
                    "SELECT coalesce(bool_and(token_jti IS NOT NULL), true) FROM access_audit.request "
                    "WHERE client_id IS NOT NULL"),
            }
    except Exception as exc:  # noqa: BLE001 - recorded, compared as a difference
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def export(upstream: Path, out: Path) -> dict:
    sys.path.insert(0, str(upstream / "ingestion"))
    import lakehouse  # upstream's module (patched copy on the adapted side)

    con = lakehouse.connect(read_only=True)
    rows = con.execute("SELECT table_schema, table_name, table_type FROM information_schema.tables "
                       "WHERE table_catalog = 'lakehouse' ORDER BY 1, 2").fetchall()
    gold_dir = out / "gold"
    shutil.rmtree(gold_dir, ignore_errors=True)
    gold_dir.mkdir(parents=True)
    counts = {}
    for schema, name, kind in rows:
        q = f'lakehouse."{schema}"."{name}"'
        try:
            counts[f"{schema}.{name}"] = con.execute(f"SELECT count(*) FROM {q}").fetchall()[0][0]
            if schema == "gold":
                con.execute(f"COPY (SELECT * FROM {q}) TO '{gold_dir / (name + '.parquet')}' (FORMAT parquet)")
        except Exception as exc:  # noqa: BLE001 - recorded, compared as a difference
            counts[f"{schema}.{name}"] = f"error: {type(exc).__name__}: {exc}"
    (out / "counts.json").write_text(json.dumps(counts, indent=2, sort_keys=True) + "\n")
    try:
        doc = storage(con, upstream)
    except Exception as exc:  # noqa: BLE001 - diagnostic only, recorded
        doc = {"error": f"{type(exc).__name__}: {exc}"}
    (out / "lakehouse_storage.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    # Raw replication slot observations (one per CDC sync, upstream ingestion/cdc_legacy.py), the
    # readings behind gold.cdc_slot_lag; every row, none dropped (regression open item, D-53).
    try:
        cur = con.execute("SELECT CAST(observed_at AS VARCHAR), slot_name, active, wal_status, retained_bytes, "
                          "pending_bytes, safe_wal_size, action FROM lakehouse.bronze._cdc_slot_status ORDER BY observed_at")
        names = [d[0] for d in cur.description]
        names[0] = "observed_at"
        slot = {"observations": [dict(zip(names, r, strict=True)) for r in cur.fetchall()]}
    except Exception as exc:  # noqa: BLE001 - diagnostic only, recorded
        slot = {"error": f"{type(exc).__name__}: {exc}"}
    (out / "cdc_slot_status.json").write_text(json.dumps(slot, indent=2, default=str) + "\n")
    (out / "cdc_capture.json").write_text(json.dumps(cdc_capture(con), indent=2, default=str) + "\n")
    (out / "export_jobs.json").write_text(json.dumps(export_jobs(), indent=2, default=str) + "\n")
    # Compared like upstream's reports (reports/data), under a name of this repository's.
    checks = out / "reports" / "data" / "pdr_state_checks.json"
    checks.parent.mkdir(parents=True, exist_ok=True)
    checks.write_text(json.dumps(state_checks(), indent=2, sort_keys=True) + "\n")
    copied = []
    for rel in REPORTS:
        src = upstream / rel
        if src.is_file():
            dest = out / "reports" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            copied.append(rel)
    keep_diagnostics(upstream, out)
    print(f"exported {len(list(gold_dir.glob('*.parquet')))} gold relations, {len(counts)} counts, "
          f"{len(copied)} reports")
    return counts


METADATA = "__ducklake_metadata_lakehouse"
CATALOG_SIZES = ("SELECT c.relname, pg_total_relation_size(c.oid) FROM pg_class c "
                 "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relkind = 'r' AND n.nspname = 'public'")


def _table_entry(tables: dict, key: str) -> dict:
    return tables.setdefault(key, {"data_files": 0, "active_data_files": 0, "delete_files": 0,
                                   "table_versions": 0, "inlined_rows": 0})


def cdc_capture(con) -> dict:
    """What the CDC loader consumed (A-45): its watermark (bronze._cdc_state: the commit LSN the
    last sync stored and advanced the slot to) and, per change table, the row count and an
    order-independent digest of the captured content. The digest covers the source columns, the
    operation and the position in the transaction; it leaves out the WAL position (_lsn), which
    background writes on the server shift between runs, and the load metadata (_commit_ts,
    _loaded_at, _run_id). Errors are recorded, never raised: a missing part fails the slot gate."""
    out: dict = {}
    try:
        cur = con.execute("SELECT slot_name, snapshot_lsn, last_commit_lsn FROM lakehouse.bronze._cdc_state")
        out["state"] = [dict(zip([d[0] for d in cur.description], r, strict=True)) for r in cur.fetchall()]
    except Exception as exc:  # noqa: BLE001
        out["state_error"] = f"{type(exc).__name__}: {exc}"
    tables = {}
    try:
        names = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_catalog = 'lakehouse' "
            "AND table_schema = 'bronze' AND table_name LIKE 'legacy\\_%\\_changes' ESCAPE '\\' ORDER BY 1").fetchall()]
        for name in names:
            cols = [r[0] for r in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_catalog = 'lakehouse' "
                "AND table_schema = 'bronze' AND table_name = ? ORDER BY ordinal_position", [name]).fetchall()]
            keep = [c for c in cols if not c.startswith("_")] + [c for c in ("_op", "_seq") if c in cols]
            row = ", ".join(f'CAST("{c}" AS VARCHAR)' for c in keep)
            n, digest = con.execute(
                f"SELECT count(*), md5(coalesce(string_agg(h, '' ORDER BY h), '')) FROM "
                f"(SELECT md5(CAST(list_value({row}) AS VARCHAR)) AS h FROM lakehouse.bronze.{name})").fetchall()[0]
            tables[name] = {"rows": n, "digest": digest, "columns": keep}
    except Exception as exc:  # noqa: BLE001
        out["changes_error"] = f"{type(exc).__name__}: {exc}"
    out["changes"] = tables
    return out


def storage(con, upstream: Path) -> dict:
    """Where the lakehouse keeps each table (regression diagnostics, docs/13 §11): per table its
    Parquet data files (all, and those of the current snapshot), delete files and rows inlined in
    the catalog database; the catalog's relations and their sizes; the Parquet files on local
    disk, as upstream's benchmark counts them (none on the adapted side: object storage)."""
    m = METADATA

    def q(sql):
        return con.execute(sql).fetchall()

    tables = {}
    for schema, name, files, active, dels in q(f"""
            SELECT s.schema_name, t.table_name,
                   (SELECT count(*) FROM {m}.ducklake_data_file f WHERE f.table_id = t.table_id),
                   (SELECT count(*) FROM {m}.ducklake_data_file f
                     WHERE f.table_id = t.table_id AND f.end_snapshot IS NULL),
                   (SELECT count(*) FROM {m}.ducklake_delete_file d WHERE d.table_id = t.table_id)
            FROM {m}.ducklake_table t JOIN {m}.ducklake_schema s ON s.schema_id = t.schema_id"""):
        e = _table_entry(tables, f"{schema}.{name}")
        e["data_files"] += files
        e["active_data_files"] += active
        e["delete_files"] += dels
        e["table_versions"] += 1
    for schema, name, rel in q(f"""
            SELECT s.schema_name, t.table_name, i.table_name FROM {m}.ducklake_inlined_data_tables i
            JOIN {m}.ducklake_table t ON t.table_id = i.table_id
            JOIN {m}.ducklake_schema s ON s.schema_id = t.schema_id"""):
        _table_entry(tables, f"{schema}.{name}")["inlined_rows"] += q(f'SELECT count(*) FROM {m}."{rel}"')[0][0]
    sql = CATALOG_SIZES.replace("'", "''")
    catalog = {r: int(b) for r, b in q(f"SELECT * FROM postgres_query('{m}', '{sql}')")}
    disk = upstream / "data" / "lakehouse"
    return {"tables": dict(sorted(tables.items())),
            "totals": {k: sum(t[k] for t in tables.values())
                       for k in ("data_files", "active_data_files", "delete_files", "inlined_rows")},
            "catalog_relations": {"count": len(catalog), "bytes": sum(catalog.values()),
                                  "inlined_data_relations": sum(r.startswith("ducklake_inlined_data_") for r in catalog),
                                  "sizes": dict(sorted(catalog.items()))},
            "local_parquet_files": len(list(disk.rglob("*.parquet"))) if disk.is_dir() else None}


def after_scale(upstream: Path, out: Path, scenario: str) -> dict:
    """The exact data items of the scale suite and the memory facts of its run."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "adapters"))
    from pdr_adapters import memory

    run_dir = upstream / "data" / "scale" / scenario
    manifest = json.loads((run_dir / "evidence" / "manifest.json").read_text())
    facts = manifest["facts"]

    def value(name):
        f = facts.get(name)
        return f.get("value") if isinstance(f, dict) else None

    exact = {"upstream dataset.fingerprint": value("dataset.fingerprint")}
    for name in ("seeds.change_batch", "parameters.as_of", "parameters.change_batch_clock",
                 "parameters.change_batch_events", "parameters.events_per_row", "parameters.names"):
        exact[f"change batch {name}"] = value(name)
    for table, t in legacy_tables().items():
        exact[f"legacy after change batch {table}"] = t
    path = out / "fingerprint.json"
    doc = json.loads(path.read_text()) if path.is_file() else {}
    doc.pop("digest", None)
    doc["exact"] = exact
    doc["digest"] = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    bench = json.loads((run_dir / "benchmark.json").read_text())
    (out / "memory.json").write_text(json.dumps(memory.facts(bench), indent=2) + "\n")
    print(f"exact data: initial dataset {exact['upstream dataset.fingerprint']}, "
          f"{sum(k.startswith('legacy after') for k in exact)} legacy tables after the change batch")
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=["fingerprint", "after-scale", "export"])
    ap.add_argument("--upstream", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--files-only", action="store_true", help="fingerprint: generated files only")
    ap.add_argument("--scenario", default=f"{os.environ.get('SCALE', '1')}x", help="after-scale: the factor's directory")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.what == "fingerprint":
        fingerprint(args.upstream.resolve(), args.out.resolve(), args.files_only)
    elif args.what == "after-scale":
        after_scale(args.upstream.resolve(), args.out.resolve(), args.scenario)
    else:
        export(args.upstream.resolve(), args.out.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
