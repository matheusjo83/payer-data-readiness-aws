#!/usr/bin/env python3
"""Python command for the cdc-check target, used only by run.py: the changes with a seed, and what they changed.

    ci-matched     a fixed batch: seed 42 and the generator's date (EQ_CDC_EVIDENCE)
    ci, method 2   upstream's own command with one more argument, the run's seed (EQ_CHANGE_SEED, EQ_CHANGE_EVIDENCE);
                   the rows it changed are recorded, so that the sides can be compared (M2)
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.equivalence.snapshot import DEFAULT_LEGACY, legacy_tables

SIMULATOR = "legacy_db/seed/simulate_changes.py"
RECIPE = ["--events", "200", "--duration", "20"]


def legacy_rows() -> dict[str, dict[str, dict]]:
    """Every row of the legacy tables by primary key, without its timestamps: upstream's changes carry the wall clock."""
    import psycopg

    out = {}
    with psycopg.connect(os.environ.get("LEGACY_PG_DSN", DEFAULT_LEGACY)) as con:
        for (table,) in con.execute("SELECT table_name FROM information_schema.tables WHERE table_type = 'BASE TABLE' "
                                    "AND table_schema = 'public' ORDER BY 1").fetchall():
            q = f'public."{table}"'
            key = [r[0] for r in con.execute("SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND "
                                             "a.attnum = ANY(i.indkey) WHERE i.indrelid = %s::regclass AND i.indisprimary ORDER BY 1", [q])]
            clock = [r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' "
                                               "AND table_name = %s AND data_type LIKE 'timestamp%%'", [table])]
            if not key:
                raise SystemExit(f"{table} has no primary key: its changes cannot be followed")
            rows = con.execute(f"SELECT to_jsonb(t) - %s::text[] FROM {q} t", [clock]).fetchall()
            out[table] = {"|".join(str(r[k]) for k in key): r for (r,) in rows}
    return out


def changes(before: dict, after: dict) -> list[dict]:
    """The rows that differ: new ones whole, removed ones by key, changed ones with their new values."""
    out = []
    for table in sorted(before.keys() | after.keys()):
        b, a = before.get(table, {}), after.get(table, {})
        for key in sorted(b.keys() | a.keys()):
            if b.get(key) == a.get(key):
                continue
            kind = "insert" if key not in b else "delete" if key not in a else "update"
            values = {k: v for k, v in a.get(key, {}).items() if b.get(key, {}).get(k) != v or kind == "insert"}
            out.append({"table": table, "key": key, "change": kind, "values": values})
    return out


def digest(doc) -> str:
    return hashlib.sha256(json.dumps(doc, sort_keys=True, default=str).encode()).hexdigest()


def seeded(python: str, args: list[str]) -> int:
    out, seed = Path(os.environ["EQ_CHANGE_EVIDENCE"]), int(os.environ["EQ_CHANGE_SEED"])
    if out.exists():
        raise SystemExit("the seeded change simulator was invoked more than once")
    day, before = dt.date.today().isoformat(), legacy_rows()
    rc = subprocess.run([python, *args, "--seed", str(seed)]).returncode
    if rc:
        return rc
    found = changes(before, legacy_rows())
    if not found:
        raise SystemExit("the seeded changes changed nothing")
    counts: dict[str, int] = {}
    for c in found:
        counts[f"{c['table']} {c['change']}"] = counts.get(f"{c['table']} {c['change']}", 0) + 1
    out.write_text(json.dumps({"schema": "pdr-seeded-changes/1", "seed": seed, "days": sorted({day, dt.date.today().isoformat()}),
                               "before": {t: digest(rows) for t, rows in before.items()}, "digest": digest(found),
                               "counts": counts, "changes": found}, indent=1, default=str) + "\n")
    return 0


def main() -> int:
    args = sys.argv[1:]
    python = os.environ["EQ_CDC_PYTHON"]
    if not args or args[0] != SIMULATOR:
        os.execv(python, [python, *args])

    if args[1:] != RECIPE:
        raise SystemExit("the pinned cdc-check simulator recipe changed; review the seeded changes")
    if "EQ_CHANGE_SEED" in os.environ:
        return seeded(python, args)
    out = Path(os.environ["EQ_CDC_EVIDENCE"])
    if out.exists():
        raise SystemExit("the matched CDC simulator was invoked more than once")
    generation = json.loads(Path("data/generation/legacy.json").read_text())
    as_of = date.fromisoformat(generation["as_of"]).isoformat()
    batch = {"events": 200, "duration": 0, "seed": 42, "as-of": as_of, "names": "original"}
    before = legacy_tables()
    command = [python, SIMULATOR]
    for name, value in batch.items():
        command.extend([f"--{name}", str(value)])
    rc = subprocess.run(command).returncode
    if rc:
        return rc
    after = legacy_tables()
    if not before or before.keys() != after.keys() or before == after:
        raise SystemExit("matched CDC replay did not record a change against the same legacy tables")
    out.write_text(json.dumps({"batch": batch, "before": before, "after": after}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
