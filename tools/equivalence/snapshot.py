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
import shutil
import sys
from pathlib import Path

DEFAULT_LEGACY = "host=localhost port=5433 dbname=payer_legacy user=legacy password=legacy"
# Upstream v3.5.0 .github/workflows/ci.yml, "Upload reports" and "Upload quality snapshot".
REPORTS = [
    "data/sof_conformance.json", "data/slot_drill.json", "data/fhir_publish.json", "data/fhir_publish_provider.json",
    "data/fhir_api.json", "data/fhir_provider_api.json", "data/fhir_security.json", "data/fhir_prior_auth.json",
    "data/cdc_reconcile.json", "data/scale/summary.json", "data/scale/check.json", "data/quality_snapshot.json", "data/quality_check.json", "data/dbt_run_results.json",
    *[f"data/fhir_validation_{m}/summary.json" for m in
      ("carin-bb", "pdex", "provider-access", "payer-to-payer", "prior-auth")],
]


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
NOT_DATASET_SCHEMAS = ("pas_notify",)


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
            counts[f"{schema}.{name}"] = con.execute(f"SELECT count(*) FROM {q}").fetchone()[0]
            if schema == "gold":
                con.execute(f"COPY (SELECT * FROM {q}) TO '{gold_dir / (name + '.parquet')}' (FORMAT parquet)")
        except Exception as exc:  # noqa: BLE001 - recorded, compared as a difference
            counts[f"{schema}.{name}"] = f"error: {type(exc).__name__}: {exc}"
    (out / "counts.json").write_text(json.dumps(counts, indent=2, sort_keys=True) + "\n")
    copied = []
    for rel in REPORTS:
        src = upstream / rel
        if src.is_file():
            dest = out / "reports" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            copied.append(rel)
    print(f"exported {len(list(gold_dir.glob('*.parquet')))} gold relations, {len(counts)} counts, "
          f"{len(copied)} reports")
    return counts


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
