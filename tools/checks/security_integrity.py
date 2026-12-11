#!/usr/bin/env python3
"""Integrity of the security suites: no required scenario disappears without a recorded reason.

Merges of 2026-12-11 dropped security mutations twice, silently: a conflict in a mutation list
was resolved by keeping one side (386a968 lost 18 watchdog mutations; 3aba118 lost 9 A-81
mutations). The suites still passed, because a mutation that is not listed never runs. A count
would not have caught it either: other mutations were added in the same merges.

So every required scenario is registered by a stable identifier, in one file per change under
tools/checks/required/ (a change adds its own file, so a merge that keeps one side of a mutation
list cannot also drop another change's register: the two files never conflict). This check fails
when:

- a registered mutation is no longer in its runner, or the code it mutates is gone (the text it
  replaces no longer occurs exactly once: the control itself was removed or rewritten);
- a registered unit test, or Terraform test run, no longer exists;
- a mutation in a runner is registered by no file (a new control without a register);
- an identifier is registered twice, or retired without a reason and a decision.

A legitimate removal stays possible: move the identifier to the file's `retired` list with the
reason and the decision (an approval ID or a pull request). Standard library only: it reads the
mutation runners and parses the test sources, it runs nothing.

    python tools/checks/security_integrity.py [--list]
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = ROOT / "tools" / "checks" / "required"
RUNNERS = {  # kind -> (runner file, base directory of Mutation.path)
    "lease_mutations": ("tools/checks/lease_mutations.py", ""),
    "iam_mutations": ("tools/checks/iam_mutations.py", "infra/terraform"),
}
KINDS = (*RUNNERS, "unittest", "terraform_test")
ID = re.compile(r"^[A-Za-z0-9_.:/-]+$")
RUN = re.compile(r'^run\s+"([^"]+)"', re.MULTILINE)


def load_runner(kind: str):
    path, _ = RUNNERS[kind]
    spec = importlib.util.spec_from_file_location(f"_integrity_{kind}", ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses resolve their module by name
    spec.loader.exec_module(mod)
    return mod.MUTATIONS


def mutation_problems(kind: str, mutations) -> tuple[dict, list[str]]:
    """The runner's mutations by name, and whether each still applies to the code."""
    base = ROOT / RUNNERS[kind][1]
    by_name, problems = {}, []
    for m in mutations:
        if m.name in by_name:
            problems.append(f"{kind}: {m.name} is listed twice in the runner")
        by_name[m.name] = m
        target = base / m.path
        if not target.exists():
            problems.append(f"{kind}: {m.name}: {m.path} does not exist")
            continue
        text = target.read_text()
        for old, _new in ((m.old, m.new), *getattr(m, "also", ())):
            if text.count(old) != 1:
                problems.append(f"{kind}: {m.name}: the code it mutates occurs {text.count(old)} times in {m.path} "
                                "(the control was removed or rewritten)")
                break
            text = text.replace(old, _new)
    return by_name, problems


def unit_tests() -> set[str]:
    """Every test method as module.Class.method, from the sources (nothing is imported)."""
    ids = set()
    for path in sorted((ROOT / "tests").rglob("test_*.py")):
        mod = ".".join(path.relative_to(ROOT).with_suffix("").parts)
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef) and item.name.startswith("test"):
                        ids.add(f"{mod}.{node.name}.{item.name}")
    return ids


def terraform_tests() -> set[str]:
    """Every `run` block as path::name."""
    ids = set()
    for path in sorted((ROOT / "infra" / "terraform").rglob("*.tftest.hcl")):
        rel = path.relative_to(ROOT).as_posix()
        ids.update(f"{rel}::{name}" for name in RUN.findall(path.read_text()))
    return ids


def load_registers() -> tuple[list[dict], list[str]]:
    regs, problems = [], []
    for path in sorted(REQUIRED.glob("*.json")):
        try:
            doc = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            problems.append(f"{path.name}: not JSON: {exc}")
            continue
        doc["_file"] = path.name
        for field in ("group", "decision", "required"):
            if not doc.get(field):
                problems.append(f"{path.name}: {field} is missing")
        for kind in doc.get("required", {}):
            if kind not in KINDS:
                problems.append(f"{path.name}: unknown kind {kind}")
        for r in doc.get("retired", []):
            if not (r.get("id") and r.get("kind") in KINDS and r.get("reason") and r.get("decision")):
                problems.append(f"{path.name}: a retired entry needs id, kind, reason and decision: {r}")
        regs.append(doc)
    if not regs:
        problems.append("no register in tools/checks/required/")
    return regs, problems


def check() -> tuple[list[str], dict]:
    regs, problems = load_registers()
    runners = {}
    for kind in RUNNERS:
        by_name, p = mutation_problems(kind, load_runner(kind))
        runners[kind] = by_name
        problems += p
    present = {**{k: set(v) for k, v in runners.items()}, "unittest": unit_tests(), "terraform_test": terraform_tests()}

    seen: dict[tuple[str, str], str] = {}
    retired = {(r["kind"], r["id"]) for doc in regs for r in doc.get("retired", []) if r.get("kind") in KINDS}
    for doc in regs:
        for kind, ids in doc.get("required", {}).items():
            if kind not in KINDS:
                continue
            for i in ids:
                if not ID.match(i):
                    problems.append(f"{doc['_file']}: {kind}: malformed identifier {i!r}")
                if (kind, i) in seen:
                    problems.append(f"{doc['_file']}: {kind}: {i} is also registered by {seen[(kind, i)]}")
                seen[(kind, i)] = doc["_file"]
                if (kind, i) in retired:
                    problems.append(f"{doc['_file']}: {kind}: {i} is both required and retired")
                elif i not in present[kind]:
                    problems.append(f"{doc['_file']}: {kind}: {i} is required but missing "
                                    "(removed? retire it with a reason and a decision)")
    for kind in RUNNERS:
        for name in sorted(present[kind]):
            if (kind, name) not in seen and (kind, name) not in retired:
                problems.append(f"{kind}: {name} is in the runner but registered by no file in tools/checks/required/")
    summary = {"registers": len(regs),
               "required": {k: sum(len(d.get("required", {}).get(k, [])) for d in regs) for k in KINDS},
               "retired": len(retired),
               "present": {k: len(v) for k, v in present.items()}}
    return problems, summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true", help="print the registered identifiers by file")
    args = ap.parse_args(argv)
    problems, summary = check()
    if args.list:
        for doc in load_registers()[0]:
            for kind, ids in doc.get("required", {}).items():
                for i in ids:
                    print(f"{doc['_file']}\t{kind}\t{i}")
    for p in problems:
        print(f"FAIL {p}")
    req = summary["required"]
    print(f"{summary['registers']} registers; required: " + ", ".join(f"{k} {req[k]}" for k in KINDS)
          + f"; retired {summary['retired']}; {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
