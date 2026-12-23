"""The derived pdr.cec/1.0 document: the original one, plus what the preserved evidence shows and the
original left out. A new document (kit governance, section 4): it names the original in
provenance.sources and each change in provenance.transformations. The contract is not extended."""

from __future__ import annotations

import copy

from eef.providers.aws import collectors, platform
from tools.eef_report import NAME, VERSION
from tools.eef_report.figures import dbt_kinds, recovered
from tools.evidence import workload_facts

NOTE = "recovered after the run from the preserved task log"


def derive(original: dict, f: dict) -> dict:
    doc = copy.deepcopy(original)
    steps = [f"experiment.title and application.version: '{f['original_release_label']}' replaced by the run's tag {f['version']}"]
    doc["experiment"]["title"] = f"{f['campaign']} on AWS ({f['version']})"
    doc["experiment"]["collection_mode"] = "retrospective"
    doc["application"]["version"] = f["version"]
    got = recovered(f)
    if got:
        w = f["workload"]
        values = {"toolchain.dbt_version": w["facts"].get("dbt.version"), "dataset.generator": workload_facts.generator(w),
                  "fhir.resources_by_type": workload_facts.fhir_by_type(w)}
        for rec in doc["platform"]["aws"]["indicators"]:
            if rec["name"] in got:
                rec.update(value=values[rec["name"]], classification="measured", source="task logs", limitations=[NOTE])
        by = {r["name"]: r for r in doc["platform"]["aws"]["indicators"]}
        dataset = collectors._dataset({k: by[k] for k in ("dataset.generator", "fhir.resources_by_type") if k in got})
        if dataset:
            doc["dataset"] = dataset
        for c in doc["configuration"]:
            if c["key"] == "toolchain.dbt_version" and "toolchain.dbt_version" in got:
                c["value"] = {"value": values["toolchain.dbt_version"], "status": "observed", "source": "task logs", "note": NOTE}
        doc["configuration"] = [c for c in doc["configuration"] if not (c["key"] == "dataset.generator" and dataset)]
        steps.append(f"{', '.join(sorted(got))}: {NOTE}, with the allowlist of tools/evidence/workload_facts.py")
    i = f["infrastructure"]
    if i["created"]:
        for r in doc["resources"]:
            made = i["created"].get(r["native_type"], 0)
            count = {"unit": "count", "status": "observed"}
            r["phases"]["provisioned"] = {"value": made, **count, "source": "Terraform apply log"}
            if i["removed"] is not None:
                r["phases"]["after_cleanup"] = {"value": made - i["removed"].get(r["native_type"], 0), **count,
                                                "source": "Terraform apply and destroy logs"}
        steps.append("resources: provisioned and after_cleanup counted per type from Terraform's logs")
    seen = {s["path"] for s in doc["provenance"]["sources"]}
    doc["provenance"]["sources"] += [{"path": s["path"], "sha256": s["sha256"], "role": "original"} for s in f["sources"] if s["path"] not in seen]
    doc["provenance"]["transformations"] += steps
    doc["provenance"]["generator"] = {"name": NAME, "version": VERSION}
    doc["limitations"].append("Retrospective document: derived from the original one, which is unchanged. The outcome, the classification and the "
                              "count of required indicators are the original ones.")
    kinds = dbt_kinds(f)
    if kinds:
        doc["limitations"].append(f"quality.dbt_summary counts dbt results, not only tests: {f['dbt'][-1]['total']} results are {kinds['tests']} tests "
                                  f"({kinds['tests_passed']} passed, {f['dbt'][-1]['warn']} warned) and {kinds['built']} models and seeds built.")
    if any(s["peak_rss_mb"] is not None for s in f["steps"]):
        doc["limitations"].append("performance.memory_peak_mb is the peak RSS, in MiB, of the largest process of each step, not the container's total.")
    errors = platform.validate(doc)
    if errors:
        raise ValueError(f"derived document of {f['version']} breaks the contract: {errors[:5]}")
    return doc
