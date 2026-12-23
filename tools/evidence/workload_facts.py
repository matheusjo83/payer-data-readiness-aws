"""Facts the workload prints in its task logs: generator settings, dbt version, rows loaded, dbt
warnings and coverage (0.8-96). An allowlist: only the patterns below are read, and nothing else of
a log line is kept. A fact whose line is absent is absent from the result, never guessed.

Used by the Evidence Collector during a run and by tools/eef_report on preserved logs, so a value
recovered later and a value collected live are read the same way. Standard library only, no cloud call.
"""

from __future__ import annotations

import json
import re

# CloudWatch Logs filter: any of these terms. Only what `parse` reads for the EEF indicators.
FILTER = '?"Running with dbt=" ?"[success] synthea." ?"Population: " ?"Seed: " ?"Location: " ?"reference date"'

ANSI = re.compile(r"\x1b\[[0-9;]*m")
SCALARS = (
    ("dbt.version", re.compile(r"Running with dbt=([\d.]+\w*)"), str),
    ("synthea.population_requested", re.compile(r"^Population: (\d+)$"), int),
    ("synthea.seed", re.compile(r"^Seed: (-?\d+)$"), int),
    ("synthea.location", re.compile(r"^Location: ([A-Za-z .'-]+(?:, [A-Za-z .'-]+)?)$"), str),
)
GROUPS = (
    (re.compile(r"Registered adapter: (\w+)=([\d.]+\w*)"), ("dbt.adapter", "dbt.adapter_version"), (str, str)),
    (re.compile(r"\(Synthea (v[\d.]+), reference date (\d{8}), end date (\d{8})\)"),
     ("synthea.version", "synthea.reference_date", "synthea.end_date"), (str, str, str)),
    (re.compile(r"Records: total=(\d+), alive=(\d+), dead=(\d+)"),
     ("synthea.patients_total", "synthea.patients_alive", "synthea.patients_deceased"), (int, int, int)),
    (re.compile(r"Loaded: (\d+) member rows \((\d+) duplicates\), (\d+) providers, (\d+) claims, (\d+) claim lines "
                r"\((\d+) orphans\), (\d+) prior auths"),
     ("legacy.member_rows", "legacy.duplicate_members", "legacy.providers", "legacy.claims", "legacy.claim_lines",
      "legacy.orphan_claim_lines", "legacy.prior_auths"), (int,) * 7),
    (re.compile(r"PBM feed: (\d+) cardholders .*\}\), (\d+) pharmacies, (\d+) claims"),
     ("pbm.cardholders", "pbm.pharmacies", "pbm.claims"), (int, int, int)),
    (re.compile(r"Found (\d+) models, (\d+) data tests, (\d+) seeds, (\d+) sources, (\d+) macros, (\d+) unit tests"),
     ("dbt.models", "dbt.data_tests", "dbt.seeds", "dbt.sources", "dbt.macros", "dbt.unit_tests"), (int,) * 6),
    (re.compile(r"(\d+) clients \((\d+) providers\) written"), ("smart.clients", "smart.provider_clients"), (int, int)),
)
NODE_START = re.compile(r"\d+ of \d+ START (seed file|sql \w+ model|python \w+ model|test|unit_test) (\S+)")
NODE_END = re.compile(r"\d+ of \d+ (OK|PASS|WARN|FAIL|ERROR|SKIP|NO-OP)\b(.*?)[ .]*\[[^\]]*\]\s*$")
LOADED = re.compile(r"\[success\] (\w+)\.([\w.]+) -> (bronze\.\w+) \((\d+) rows")
WARNING = re.compile(r"\d+ of \d+ WARN (\d+) (\w+)")
COVERAGE = re.compile(r"^(gold|silver)\s+(\d+)\s+([\d.]+)%\s+([\d.]+)%\s+(\d+)\s+([\d.]+)%\s+([\d.]+)%")


def message(raw: str) -> tuple[str, str]:
    """(step, text) of one log line; pdr-step wraps the workload's output in JSON."""
    step, text = "", raw
    try:
        doc = json.loads(raw)
    except ValueError:
        doc = None
    if isinstance(doc, dict):
        step, text = str(doc.get("step") or doc.get("pdr_step") or ""), str(doc.get("message") or "")
    return step, ANSI.sub("", text).strip()


def parse(lines: list[str]) -> dict:
    """{"facts": {name: value}, "loaded": [...], "dbt_warnings": [...], "dbt_coverage": [...]}.
    A step that was retried prints its lines again: the last one wins."""
    facts: dict = {}
    loaded: dict[str, dict] = {}
    warnings: dict[str, int] = {}
    coverage: dict[str, dict] = {}
    for raw in lines:
        step, text = message(raw)
        for name, rx, cast in SCALARS:
            m = rx.search(text)
            if m:
                facts[name] = cast(m.group(1))
        for rx, names, casts in GROUPS:
            m = rx.search(text)
            if m:
                facts.update({n: c(v) for n, c, v in zip(names, casts, m.groups(), strict=True)})
        m = LOADED.search(text)
        if m:
            loaded[m.group(3)] = {"step": step, "source": m.group(1), "object": m.group(2), "table": m.group(3),
                                  "rows": int(m.group(4))}
        m = WARNING.search(text)
        if m:
            warnings[m.group(2)] = int(m.group(1))
        m = COVERAGE.search(text)
        if m:
            coverage[m.group(1)] = {"layer": m.group(1), "models": int(m.group(2)), "models_documented_pct": float(m.group(3)),
                                    "models_tested_pct": float(m.group(4)), "columns": int(m.group(5)),
                                    "columns_documented_pct": float(m.group(6)), "columns_tested_pct": float(m.group(7))}
    return {"facts": facts, "loaded": list(loaded.values()),
            "dbt_warnings": [{"test": k, "rows": v} for k, v in warnings.items()], "dbt_coverage": list(coverage.values())}


def dbt_nodes(lines: list[str]) -> dict:
    """{node: "kind: result"} for every node dbt announced; one without a result says so."""
    kinds, results = {}, {}
    for raw in lines:
        text = message(raw)[1]
        if m := NODE_START.search(text):
            kinds[m[2]] = m[1]
        elif (m := NODE_END.search(text)) and m[2].split():
            results[m[2].split()[-1].rstrip(".")] = m[1]
    return {n: f"{kinds.get(n, 'kind unknown')}: {results.get(n, 'no result')}" for n in {**kinds, **results}}


def fhir_by_type(parsed: dict) -> dict[str, int]:
    """FHIR resources per type: one NDJSON line, so one resource, per row of the raw load."""
    return {x["object"]: x["rows"] for x in parsed.get("loaded", []) if x["source"] == "synthea"}


def generator(parsed: dict) -> dict:
    """The Synthea settings as the generator printed them (empty when it did not run)."""
    f = parsed.get("facts", {})
    return {k.split(".", 1)[1]: v for k, v in f.items() if k.startswith("synthea.") and not k.startswith("synthea.patients")}
