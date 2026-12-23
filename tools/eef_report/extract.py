"""Original evidence -> facts.json: one document per attempt, with every source file's SHA-256.

A source listed in a checksum file next to it (SHA256SUMS, PACKAGE-SHA256SUMS, SHA256SUMS.all) must
match it; a mismatch stops the extraction. A source without one is recorded as "hashed now". Values
are allowlisted: no ARN, account, identifier or free log text is copied.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

from tools.eef_report import NAME, VERSION
from tools.evidence import workload_facts

ROOT = Path(__file__).resolve().parents[2]
PRICES = ("rds.pg.db.t4g.small.single-az.hour", "rds.pg.gp3.single_az.gb_month", "fargate.x86.vcpu_hour", "fargate.x86.gb_hour",
          "vpc.public_ipv4.in_use.hour", "secretsmanager.secret.month")
SUMS = ("SHA256SUMS", "PACKAGE-SHA256SUMS", "SHA256SUMS.all")
CREATED = re.compile(r"(?:^|\.)((?:aws|terraform)_\w+)\.[\w-]+(?:\[[^\]]*\])?: Creation complete")
REMOVED = re.compile(r"(?:^|\.)((?:aws|terraform)_\w+)\.[\w-]+(?:\[[^\]]*\])?: Destruction complete")


# Fixed names in the Terraform code ("pipeline", "legacy"), for the components the architecture figure lists.
NAMED = re.compile(r"\.(aws_ecs_task_definition|aws_sfn_state_machine|aws_db_instance|aws_s3_bucket|aws_secretsmanager_secret)"
                   r'\.this\["([a-z0-9-]+)"\]: Creation complete')


class ChecksumMismatch(Exception):
    pass


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Sources:
    """Files read for one attempt, each verified against the checksum files above it."""

    def __init__(self, root: Path):
        self.root, self.rows = root, {}

    def read(self, rel: str) -> Path:
        p = self.root / rel
        if rel not in self.rows:
            digest, how = sha256(p), "hashed now"
            for d in p.parents:
                if d == self.root:
                    break
                for name in SUMS:
                    want = self._listed(d / name, p.relative_to(d).as_posix())
                    if want and want != digest:
                        raise ChecksumMismatch(f"{rel}: {name} lists {want}, the file is {digest}")
                    if want and how == "hashed now":
                        how = f"verified against {(d / name).relative_to(self.root).as_posix()}"
            self.rows[rel] = {"path": rel, "sha256": digest, "check": how}
        return p

    @staticmethod
    def _listed(sums: Path, rel: str) -> str | None:
        if not sums.is_file():
            return None
        for line in sums.read_text().splitlines():
            digest, _, name = line.partition(" ")
            if name.strip().lstrip("*").removeprefix("./") == rel:
                return digest
        return None

    def json(self, rel: str):
        return json.loads(self.read(rel).read_text())


def ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def _count(rx: re.Pattern, text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in text.splitlines():
        m = rx.search(workload_facts.ANSI.sub("", line))
        if m:
            out[m.group(1)] = out.get(m.group(1), 0) + 1
    return dict(sorted(out.items()))


def log_lines(p: Path) -> list[str]:
    doc = json.loads(p.read_text())
    return [e.get("message", "") for e in (doc.get("events", []) if isinstance(doc, dict) else doc)]


def attempt_facts(spec: dict, root: Path, github: Path | None) -> tuple[dict, dict | None]:
    """(facts, original CEC document)"""
    src = Sources(root)
    base = f"{spec['package']}/results" if spec.get("package") else f"{spec['report']}/evidence/results"
    summary = src.json(f"{base}/summary.json")
    report = src.json(f"{base}/execution/report.json" if spec.get("package") else f"{spec['report']}/report.json")
    ind = {i["name"]: {k: i[k] for k in ("value", "unit", "classification", "category", "tier", "source", "limitations")}
           for i in summary["indicators"]}
    out = {"generator": {"name": NAME, "version": VERSION}, "version": spec["version"], "campaign": "C1-smoke",
           "deployment_id": summary["identity"]["deployment_id"], "run_id": spec["run_id"],
           "editorial": {k: spec.get(k) for k in ("reached", "cause", "layer", "correction", "record")},
           "outcome": report["outcome"], "clean": report["clean"], "stages": report.get("stages") or ind["campaign.stage_outcomes"]["value"],
           "original_release_label": summary["identity"]["release"],
           "completeness": {k: summary["completeness"][k] for k in ("required", "satisfied", "gaps", "complete")},
           "indicators": ind, "simulated": any(i["classification"] == "simulated" for i in ind.values())}
    out["orchestration"], out["steps"], out["dbt"] = [], [], []
    for p in sorted((root / base / "orchestration").glob("*.json")):
        if p.name != "indicators.json":
            out["orchestration"].append(src.json(f"{base}/orchestration/{p.name}"))
    out["orchestration"].sort(key=lambda o: o["started_at"] or "")
    for p in sorted((root / base / "data-quality").glob("*.json")):
        if p.name != "indicators.json":
            doc = src.json(f"{base}/data-quality/{p.name}")
            out["steps"] += doc["steps"]
            out["dbt"] += doc["dbt"]
    out["stage_times"] = {}
    for s in ("preflight", "deploy", "smoke", "export", "destroy", "audit"):
        if (root / base / f"execution/{s}.json").exists():
            d = src.json(f"{base}/execution/{s}.json")
            out["stage_times"][s] = {k: d.get(k) for k in ("started_at", "finished_at", "outcome")}
            if s == "deploy":
                out["inputs"] = {k: (d.get("inputs") or {}).get(k) for k in ("files", "bytes")} if d.get("inputs") else None
                out["databases"] = {k: v.get("engine_version") for k, v in (d.get("databases") or {}).items()}
                out["cost_model"] = {k: (d.get("costs") or {}).get(k) for k in ("hourly_usd", "allocation_usd", "estimate_usd")}
            if s == "destroy":
                out["destroy_journal"] = len((d.get("journal") or {}).get("actions", []))
    # infrastructure: planned (plan), created and removed (Terraform's own log), remaining (audit)
    infra = {"planned": ind["infra.planned.by_type"]["value"], "created": None, "removed": None,
             "inventory_before_cleanup": ind.get("infra.observed.by_kind", {}).get("value"),
             "residual_at_audit": ind.get("audit.residual_count", {}).get("value"), "recovery_verdict": None}
    if spec.get("apply_log"):
        log = src.read(spec["apply_log"]).read_text()
        infra["created"], infra["created_names"] = _count(CREATED, log), {}
        for kind, name in sorted(NAMED.findall(workload_facts.ANSI.sub("", log))):
            infra["created_names"].setdefault(kind, []).append(name)
    elif out["stages"].get("deploy") != "success" and infra["planned"] is None:
        infra["created"] = {}  # the plan itself failed: Terraform created nothing
    if spec.get("destroy_log"):
        infra["removed"] = _count(REMOVED, src.read(spec["destroy_log"]).read_text())
    if spec.get("recovery"):
        infra["recovery_verdict"] = src.json(spec["recovery"]).get("verdict")
    out["infrastructure"] = infra
    lines = [x for rel in spec.get("task_logs", []) for x in log_lines(src.read(rel))]
    out["workload"] = workload_facts.parse(lines) if lines else None
    out["task_logs_kept"] = bool(lines)
    if github:
        jobs = [j for j in json.loads((github / f"jobs/{spec['run_id']}.json").read_text()) if j["conclusion"] != "skipped"]
        out["jobs"] = [{k: j[k] for k in ("name", "created_at", "started_at", "completed_at", "conclusion")} for j in jobs]
        for rel in (f"jobs/{spec['run_id']}.json",):
            src.rows[f"github/{rel}"] = {"path": f"github/{rel}", "sha256": sha256(github / rel), "check": "GitHub API snapshot"}
    out["prices"] = {k: v["usd"] for k, v in json.loads((ROOT / "cost/prices.us-east-1.json").read_text())["prices"].items() if k in PRICES}
    cec = f"{base}/eef/cec.json"
    original = src.json(cec) if (root / cec).exists() and not out["simulated"] else None
    out["sources"] = sorted(src.rows.values(), key=lambda r: r["path"])
    return out, original
