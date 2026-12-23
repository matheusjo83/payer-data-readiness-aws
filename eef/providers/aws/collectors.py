"""AWS adapter of the EEF: the Evidence Collector's records as a pdr.cec/1.0 document (ADR 0012).

The AWS Evidence Collector (tools/evidence/collector.py) collects inside the campaign stages with
the permissions those stages already hold; this module only maps what it collected onto the
common contract. Nothing here calls AWS. Mapping rules (tools/evidence/aws-profile.json, "eef"):

- classification -> status: measured -> observed, estimated -> estimated, simulated -> simulated,
  not_available -> not_collected, not_applicable -> not_applicable, inconclusive -> partial;
- scalar numeric indicators become metrics; scalar text indicators become configuration items;
  every indicator, scalar or not, is also kept unchanged under platform.aws.indicators;
- the campaign stages give the 13 checkpoints; a missing stage is pending (pre-cleanup) or
  not_collected with its reason; failure recovery is not_applicable in C1;
- costs keep envelope, estimate, provisional observation and billed figure apart; the billed
  figure stays pending until reconciled;
- a failed stage stays failed; nothing is reclassified.
"""

from __future__ import annotations

import re

from eef.core.checkpoints import CHECKPOINTS
from eef.core.status import V

STATUS = {"measured": "observed", "estimated": "estimated", "simulated": "simulated",
          "not_available": "not_collected", "not_applicable": "not_applicable", "inconclusive": "partial"}
UNITS = {"seconds": "s", "count": "count", "MiB": "MiB", "percent": "percent", "USD": "USD", "hours": "h",
         "resources": "count", "bytes per second": "bytes/s", "boolean": "boolean"}
# Terraform resource type prefix -> neutral category and layer.
CATEGORY = (("aws_db_", "database", "persistence"), ("aws_rds_", "database", "persistence"),
            ("aws_s3_", "object_store", "persistence"), ("aws_dynamodb_", "document_store", "control_plane"),
            ("aws_ecs_", "container_service", "processing"), ("aws_batch_", "batch_job", "processing"),
            ("aws_lambda_", "batch_job", "processing"), ("aws_sfn_", "workflow", "orchestration"),
            ("aws_ecr_", "container_registry", "control_plane"), ("aws_instance", "virtual_machine", "processing"),
            ("aws_iam_role", "identity", "identity_security"), ("aws_iam_", "access_policy", "identity_security"),
            ("aws_budgets_", "budget", "control_plane"), ("aws_vpc", "network", "campaign"),
            ("aws_subnet", "network", "campaign"), ("aws_security_group", "network", "campaign"),
            ("aws_route", "network", "campaign"), ("aws_internet_gateway", "network", "campaign"),
            ("aws_secretsmanager_", "secret", "identity_security"), ("aws_cloudwatch_log_", "logging", "observability"),
            ("aws_cloudwatch_", "monitoring", "observability"), ("aws_scheduler_", "workflow", "lifecycle"))
STAGE_OF = {"preflight": "preflight", "provisioning": "deploy", "evidence_export_before_cleanup": "export",
            "cleanup": "destroy", "post_cleanup_audit": "audit"}
OK = ("success", "succeeded", "SUCCEEDED", "clean")


def category(native_type: str) -> tuple[str, str]:
    for prefix, cat, layer in CATEGORY:
        if native_type.startswith(prefix):
            return cat, layer
    return "other", "campaign"


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9_.-]", "_", name.lower())


def _val(r: dict, value=None, unit: str | None = None) -> dict:
    status = STATUS[r["classification"]]
    v = r["value"] if value is None else value
    if status in ("not_collected", "not_applicable", "pending"):
        return V(None, status, unit=unit, source=r["source"], note="; ".join(r["limitations"]) or None)
    if status == "partial":
        return V(v, status, unit=unit, source=r["source"], note="; ".join(r["limitations"]) or None)
    return V(v, status, unit=unit, source=r["source"])


def _ts(s: str | None) -> str | None:
    if not s:
        return None
    s = s.replace("+00:00", "Z")
    return s if s.endswith("Z") else None


def _checkpoint(name: str, recs: dict, stages: dict, phase: str, fixture: bool) -> dict:
    src = "AWS Evidence Collector"
    stage = STAGE_OF.get(name)
    rec = stages.get(stage) if stage else None
    governing = {"lease_acquisition": "security.lease", "post_provision_inventory": "infra.observed.resource_count",
                 "effective_configuration": "infra.planned.compute", "execution_start": "orchestration.executions",
                 "execution_sampling": "steps.results", "functional_tests": "quality.functional"}.get(name)
    if name == "failure_recovery_tests":
        return {"name": name, "status": "not_applicable", "source": src, "errors": [],
                "limitations": ["C1 injects no faults; failure and recovery tests belong to C3"]}
    if name == "financial_reconciliation":
        return {"name": name, "status": "pending", "source": "billing (0.8-05)", "errors": [],
                "limitations": ["billing is reconciled after the billing period closes"]}
    after_cleanup = name in ("cleanup", "post_cleanup_audit", "post_provision_inventory")
    if stage:
        if not rec:
            if phase == "pre-cleanup" and after_cleanup:
                return {"name": name, "status": "pending", "source": src, "errors": [], "limitations": []}
            return {"name": name, "status": "not_collected", "source": src, "errors": [],
                    "limitations": [f"no record of the {stage} stage"]}
        outcome = str(rec.get("outcome", ""))
        if fixture:
            status = "simulated"
        elif outcome in OK:
            status = "observed"
        elif outcome in ("failure", "failed", "refused", "error"):
            status = "failed"
        else:
            status = "partial"
        c = {"name": name, "status": status, "source": f"{stage} stage record", "errors": [],
             "limitations": [] if status in ("observed", "simulated") else [f"stage outcome: {outcome or 'not recorded'}"]}
        if status == "failed":
            c["errors"] = [str(rec.get("reason") or f"{stage}: {outcome}")[:300]]
        for k, f in (("started_at", "started_at"), ("ended_at", "finished_at")):
            if _ts(rec.get(f)):
                c[k] = _ts(rec.get(f))
        return c
    r = recs.get(governing)
    if r is None:
        if phase == "pre-cleanup" and after_cleanup:
            return {"name": name, "status": "pending", "source": src, "errors": [], "limitations": []}
        return {"name": name, "status": "not_collected", "source": src, "errors": [], "limitations": [f"{governing} not recorded"]}
    status = STATUS[r["classification"]]
    return {"name": name, "status": status, "source": f"{governing} ({r['source']})", "errors": [],
            "limitations": list(r["limitations"]) if status in ("not_collected", "partial", "not_applicable") else []}


def _dataset(by: dict) -> dict:
    """The contract's dataset section: the generator's settings and the FHIR resources by type (0.8-96)."""
    gen, fhir, out = by.get("dataset.generator"), by.get("fhir.resources_by_type"), {}
    if gen and isinstance(gen["value"], dict):
        g = gen["value"]
        out = {"generator": f"Synthea {g.get('version', '(version not recorded)')}", "synthetic": True, "volume": [
            {"key": _key(f"generator.{k}"), "value": _val(gen, value=v)} for k, v in sorted(g.items()) if k not in ("seed", "version")]}
        if g.get("seed") is not None:
            out["seed"] = _val(gen, value=g["seed"])
    if fhir and isinstance(fhir["value"], dict):
        out.setdefault("volume", []).extend(
            {"key": _key(f"fhir.{k}"), "value": _val(fhir, value=v, unit="count")} for k, v in sorted(fhir["value"].items()))
    return out


def to_cec(recs: list[dict], ident: dict, comp: dict, stages: dict, phase: str, fixture: bool,
           sources: list[dict], generator_version: str) -> dict:
    """The pdr.cec/1.0 document for one campaign run. `recs` are the collector's records,
    `stages` the stage records by name, `sources` [{path, sha256, role}] of the package files."""
    by = {r["name"]: r for r in recs}

    def get(name, default=None):
        r = by.get(name)
        return default if r is None or r["value"] is None else r["value"]

    start, end = _ts(get("run.started_at")), _ts(get("run.finished_at"))
    complete = comp.get("complete", False)
    if fixture:
        cls = {"status": "simulated", "summary": "FIXTURE: offline simulation, not evidence of an AWS run"}
    elif complete:
        cls = {"status": "observed", "summary": "required C1 evidence complete"}
    else:
        cls = {"status": "partial" if phase == "final" else "pending",
               "summary": f"required C1 evidence incomplete ({phase}): {len(comp.get('gaps', []))} gap(s), "
                          f"{len(comp.get('pending_after_cleanup', []))} pending after cleanup"}
    exp_id = re.sub(r"[^A-Za-z0-9._-]", "-", f"{ident['campaign']}.{ident['deployment_id']}")[:64]
    commit = get("code.commit") or "0000000"
    upstream = str(get("upstream.version") or "unknown")
    m = re.match(r"(\S+)\s*\(([0-9a-f]{7,40})\)", upstream)
    doc = {
        "schema": "pdr.cec/1.0",
        "experiment": {"id": exp_id, "title": f"{ident['campaign']} on AWS ({ident['release']})", "kind": "campaign",
                       "authorization": str(get("authorization.approval_row") or "not recorded"),
                       "collection_mode": "simulated" if fixture else "live", "classification": cls},
        "provider": {"name": "aws", "region": _val(by["run.region"]) if "run.region" in by else V(None, "not_collected", note="not recorded")},
        "application": {"repository": "payer-data-readiness-aws", "version": ident["release"],
                        "commit": commit if re.fullmatch(r"[0-9a-f]{7,40}", commit) else "0000000",
                        "upstream": {"tag": m.group(1) if m else upstream,
                                     "commit": m.group(2) if m else "0000000"}},
        "configuration": [], "resources": [], "relations": [],
        "lifecycle": {"checkpoints": [], "events": []},
        "tests": [], "metrics": [], "security": {"identities": [], "findings": [], "controls": []}, "failures": [],
        "costs": {"original_currency": "USD", "entries": [], "reconciliation": {"status": "pending",
                                                                                "next_reading": "after the billing period closes (0.8-05)"}},
        "cleanup": {"status": "pending" if phase == "pre-cleanup" else "not_collected"},
        "provenance": {"sources": sources, "transformations": ["tools/evidence/collector.py records -> eef/providers/aws/collectors.py to_cec"],
                       "generator": {"name": "pdr-aws-evidence-collector", "version": generator_version}},
        "limitations": [],
        "platform": {"aws": {"schema": "pdr.cec.platform.aws/1.0", "profile": generator_version, "phase": phase,
                             "required_complete": bool(complete), "gaps": list(comp.get("gaps", [])),
                             "pending_after_cleanup": list(comp.get("pending_after_cleanup", [])),
                             "indicators": recs}},
        "extensions": {},
    }
    if start and end:
        doc["experiment"]["window"] = {"start": start, "end": end}
    dataset = _dataset(by)
    if dataset:
        doc["dataset"] = dataset
    for r in recs:
        unit = UNITS.get(r["unit"])
        scalar = r["value"] is None or isinstance(r["value"], (int, float, str, bool))
        if not scalar:
            continue
        if unit and unit not in ("boolean",) and (r["value"] is None or isinstance(r["value"], (int, float))) \
                and not isinstance(r["value"], bool):
            met = {"name": _key(r["name"]).replace("-", "_"), "unit": unit, "status": STATUS[r["classification"]],
                   "source": r["source"], "aggregation": "last", "context": r["category"]}
            if r["value"] is not None:
                met["summary"] = _val(r, unit=unit)
            doc["metrics"].append(met)
        elif r["category"] in ("identity", "infrastructure", "cleanup", "audit", "fhir", "data-quality") and r["name"] not in (
                "quality.functional", "smart.key_writer", "audit.audited_clean"):
            doc["configuration"].append({"key": _key(r["name"]), "value": _val(r, unit="boolean" if isinstance(r["value"], bool) else None)})
    # tests: functional outcome, SMART key writer, audited clean, one per stage outcome
    for name, title in (("quality.functional", "C1 functional validations"), ("smart.key_writer", "SMART key writer execution"),
                        ("audit.audited_clean", "independent audit: nothing left")):
        r = by.get(name)
        if r is None:
            continue
        st = STATUS[r["classification"]]
        if st in ("not_collected", "not_applicable", "pending"):
            doc["tests"].append({"id": _key(name), "title": title, "outcome": "not_run", "status": st})
            continue
        ok = r["value"] is True or r["value"] in OK
        doc["tests"].append({"id": _key(name), "title": title, "outcome": "passed" if ok else "failed",
                             "status": st if ok else "failed", "evidence": r["source"]})
    for stage, outcome in sorted((get("campaign.stage_outcomes") or {}).items()):
        if outcome in ("not run", None):
            doc["tests"].append({"id": f"stage.{stage}", "title": f"stage {stage}", "outcome": "not_run", "status": "not_applicable"})
            continue
        ok = outcome in OK
        st = ("simulated" if fixture else "observed") if ok else "failed"
        doc["tests"].append({"id": f"stage.{stage}", "title": f"stage {stage}", "outcome": "passed" if ok else "failed", "status": st})
    # resources: planned types, observed kinds
    for t, n in sorted((get("infra.planned.by_type") or {}).items()):
        cat, layer = category(t)
        r = by["infra.planned.by_type"]
        doc["resources"].append({"id": t, "category": cat, "native_type": t, "layer": layer,
                                 "phases": {"planned": _val(r, value=n, unit="count")}})
    obs = by.get("infra.observed.by_kind")
    if obs and isinstance(obs["value"], dict):
        doc["platform"]["aws"]["observed_kinds"] = obs["value"]
    # security
    for stage, used in sorted((get("security.stage_identities") or {}).items()):
        doc["security"]["identities"].append({"key": _key(f"stage.{stage}"), "value": _val(by["security.stage_identities"], value=bool(used), unit="boolean")})
    scan = get("security.image_scan")
    if isinstance(scan, dict):
        r = by["security.image_scan"]
        for sev in ("critical", "high"):
            if isinstance(scan.get(sev), int):
                doc["security"]["findings"].append({"id": f"image.pipeline.{sev}", "severity": sev, "status": STATUS[r["classification"]],
                                                    "component": "pipeline image (registry scan)",
                                                    "note": f"{scan[sev]} finding(s) of this severity"})
    for name in ("security.sbom_and_provenance", "security.lease", "security.historical_controls"):
        r = by.get(name)
        if r is not None:
            doc["security"]["controls"].append({"key": _key(name), "value": _val(r, value="recorded" if r["value"] is not None else None, unit="text")})
    # costs
    alloc = (stages.get("preflight", {}).get("estimate") or {}).get("allocation_usd")
    if alloc is not None:
        doc["costs"]["entries"].append({"kind": "authorized_envelope", "value": V(float(alloc), "simulated" if fixture else "observed", unit="USD",
                                                                                   source="campaign allocation (D-72)"),
                                        "currency": "USD", "source": "D-72"})
    for name, kind in (("cost.estimate_usd", "estimate"), ("cost.execution_estimate_usd", "estimate")):
        r = by.get(name)
        if r is not None and r["value"] is not None:
            # an estimate is estimated (or, in a fixture, a hypothesis: the contract forbids a simulated estimate)
            st, note = ("hypothesis", "fixture: example value") if fixture else ("estimated", None)
            doc["costs"]["entries"].append({"kind": kind, "value": V(r["value"], st, unit="USD", source=r["source"], note=note), "currency": "USD",
                                            "source": f"{name}: list prices, us-east-1", "service": "campaign" if name == "cost.estimate_usd" else "execution"})
    guard = get("cost.guard")
    if isinstance(guard, list) and guard and isinstance(guard[-1].get("projected_usd"), (int, float)):
        r = by["cost.guard"]
        doc["costs"]["entries"].append({"kind": "provisional_observation", "value": V(guard[-1]["projected_usd"], "simulated" if fixture else "estimated",
                                                                                     unit="USD", source="cost guard projection"),
                                        "currency": "USD", "source": r["source"]})
    billed = by.get("cost.billed_usd")
    doc["costs"]["entries"].append({"kind": "billed_gross", "value": V(None, "pending", unit="USD",
                                                                      note="; ".join(billed["limitations"]) if billed else "billing arrives later"),
                                    "currency": "USD"})
    # cleanup
    if phase == "final":
        co, res = by.get("cleanup.outcome"), by.get("audit.residual_count")
        if co is not None:
            ok = isinstance(co["value"], dict) and co["value"].get("outcome") in OK
            st = STATUS[co["classification"]] if ok or co["value"] is None else "failed"
            doc["cleanup"] = {"status": st, "verified_by": "independent audit (tag inventory, cleanup role)"}
            d = stages.get("destroy") or {}
            if _ts(d.get("started_at")):
                doc["cleanup"]["started_at"] = _ts(d["started_at"])
            if _ts(d.get("finished_at")):
                doc["cleanup"]["finished_at"] = _ts(d["finished_at"])
            if res is not None:
                doc["cleanup"]["residuals"] = [{"key": "resources", "value": _val(res, unit="count")}]
    # checkpoints
    for name in CHECKPOINTS:
        c = _checkpoint(name, by, stages, phase, fixture)
        if c["status"] == "failed" and not c["errors"]:
            c["errors"] = ["recorded as failed by the collector"]
        doc["lifecycle"]["checkpoints"].append(c)
    for name in ("run.started_at", "run.finished_at"):
        t = _ts(get(name))
        if t:
            doc["lifecycle"]["events"].append({"at": t, "name": name.split(".")[1].replace("_", " "), "source": "campaign records",
                                               "status": STATUS[by[name]["classification"]]})
    lim = ["Costs are list-price estimates (us-east-1, USD); the billed figure is pending until reconciled.",
           "Database and per-task CloudWatch metrics are not collected (no role holds GetMetricData).",
           "Historical controls are referenced, not observed in this run.",
           "Offline conformance shows the document follows the contract; it does not show the collectors work in a real run."]
    if fixture:
        lim.insert(0, "FIXTURE: produced offline from simulated records; not evidence of any cloud run.")
    if not complete:
        lim.append("The required C1 evidence is incomplete; this run is not a full experimental success.")
    doc["limitations"] = lim
    return doc
