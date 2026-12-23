"""Evidence Collector (C1): the contract, the collectors, the package and the failure behaviour.
Offline only: fake Step Functions and CloudWatch Logs clients, the fixture records, temporary
directories. Nothing here is evidence of a cloud run."""

from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.evidence import collector as EC
from tools.lifecycle import evidence

ACCOUNT = "4" * 4 + "5" * 4 + "6" * 4  # built so this file holds no literal account ID
KEY = "AKIA" + "ABCDEFGHIJKLMNOP"
T0 = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
REPO = {"upstream": "v3.9.0 (abcdef0)", "terraform": ">= 1.9", "providers": {"hashicorp/aws": "6.0.0"},
        "python": "3.12-slim", "dbt": "1.10.0"}


def ev(i, kind, minute, **details):
    e = {"id": i, "type": kind, "timestamp": T0 + dt.timedelta(minutes=minute)}
    if details:
        e[kind[0].lower() + kind[1:] + "EventDetails"] = details
    return e


def task_desc(exit_code=0, family="pdr-smoke-x-pipeline"):
    ms = int(T0.timestamp() * 1000)
    return json.dumps({"TaskDefinitionArn": "arn:aws:ecs:us-east-1:" + ACCOUNT + f":task-definition/{family}:3",
                       "TaskArn": "arn:aws:ecs:us-east-1:" + ACCOUNT + ":task/pdr-x/abc", "Cpu": "1024", "Memory": "4096",
                       "CreatedAt": ms, "PullStartedAt": ms + 5000, "PullStoppedAt": ms + 35000,
                       "StartedAt": ms + 45000, "StoppedAt": ms + 245000, "StopCode": "EssentialContainerExited",
                       "Containers": [{"ExitCode": exit_code}]})


HISTORY = [ev(1, "ExecutionStarted", 0), ev(2, "TaskStateEntered", 0, name="Seed"), ev(3, "TaskScheduled", 0),
           ev(4, "TaskFailed", 1, error="ECS.AmazonECSException", cause="ThrottlingException: Rate exceeded"),
           ev(5, "TaskScheduled", 2), ev(6, "TaskSucceeded", 5, output=task_desc()),
           ev(7, "TaskStateExited", 5, name="Seed"), ev(8, "ExecutionSucceeded", 5)]


class FakeSfn:
    def __init__(self, events, pages=2):
        self.events, self.pages = events, pages

    def get_execution_history(self, executionArn, includeExecutionData, maxResults, nextToken=None):
        half = len(self.events) // 2
        if nextToken is None and self.pages == 2:
            return {"events": self.events[:half], "nextToken": "t"}
        return {"events": self.events[half:] if nextToken else self.events}


class Paginator:
    def __init__(self, pages):
        self.pages = pages

    def paginate(self, **kw):
        return self.pages(kw)


class FakeLogs:
    def __init__(self, lines, fail=False):
        self.lines, self.fail, self.calls = lines, fail, []

    def get_paginator(self, name):
        if self.fail:
            raise RuntimeError("AccessDenied")
        if name == "describe_log_groups":
            return Paginator(lambda kw: [{"logGroups": [{"logGroupName": kw["logGroupNamePrefix"] + "pipeline"}]}])
        self.calls.append(name)
        return Paginator(lambda kw: [{"events": [{"message": m} for m in self.lines]}])


class CollectorsTest(unittest.TestCase):
    def test_history_summary_counts_retries_throttling_and_reads_the_task(self):
        s = EC.summarize_history(EC.fetch_history(FakeSfn(HISTORY), "arn"), "prepare")
        self.assertEqual((s["status"], s["seconds"], s["retries"], s["throttling"]), ("SUCCEEDED", 300.0, 1, 1))
        self.assertEqual(s["states"][0]["name"], "Seed")
        t = s["tasks"][0]
        self.assertEqual((t["family"], t["exit_codes"], t["startup_seconds"], t["pull_seconds"], t["run_seconds"]),
                         ("pdr-smoke-x-pipeline", [0], 45.0, 30.0, 200.0))
        self.assertNotIn(ACCOUNT, json.dumps(s))  # never an ARN or an account

    def test_timeouts_and_aborts(self):
        h = [ev(1, "ExecutionStarted", 0), ev(2, "TaskStateEntered", 0, name="S"), ev(3, "TaskTimedOut", 9, error="States.Timeout"),
             ev(4, "ExecutionAborted", 10)]
        s = EC.summarize_history(h, "m")
        self.assertEqual((s["status"], s["timeouts"], s["aborted"]), ("ABORTED", 1, True))

    def test_step_lines_and_dbt_summary_from_the_json_wrapper(self):
        lines = [json.dumps({"pdr_step": "seed", "exit_code": 0, "seconds": 12.5, "cgroup_memory_peak_mb": 800.0,
                             "cgroup": {"mean_cpu_pct": 55.0}, "artifacts_published": {"files": 3, "bytes": 100}}),
                 json.dumps({"time": "t", "step": "lakehouse", "stream": "stdout",
                             "message": "Done. PASS=118 WARN=1 ERROR=0 SKIP=2 NO-OP=0 REUSED=0 TOTAL=121"}),
                 "unrelated line PASS without the format"]
        out = EC.parse_step_lines(EC.fetch_step_lines(FakeLogs(lines), "pdr-smoke-x", 0, 1))
        self.assertEqual(out["steps"][0]["artifacts_published"], {"files": 3, "bytes": 100})
        self.assertEqual(out["steps"][0]["mean_cpu_pct"], 55.0)
        self.assertEqual(out["dbt"], [{"pass": 118, "warn": 1, "error": 0, "skip": 2, "no_op": 0, "total": 121}])

    def test_planned_infrastructure_keeps_allowlisted_fields_only(self):
        plan = {"resource_changes": [
            {"type": "aws_ecs_task_definition", "change": {"actions": ["create"], "after": {
                "family": "f", "cpu": "1024", "memory": "4096", "execution_role_arn": "arn:aws:iam::" + ACCOUNT + ":role/x",
                "runtime_platform": [{"cpu_architecture": "ARM64"}]}}},
            {"type": "aws_iam_role", "change": {"actions": ["create"], "after": {"arn": "arn:aws:iam::" + ACCOUNT + ":role/y"}}},
            {"type": "aws_s3_bucket", "change": {"actions": ["no-op"], "after": {}}}]}
        p = EC.planned_infrastructure(plan)
        self.assertEqual((p["resource_count"], p["by_type"]), (2, {"aws_ecs_task_definition": 1, "aws_iam_role": 1}))
        self.assertEqual(p["compute"][0]["cpu_architecture"], "ARM64")
        self.assertNotIn(ACCOUNT, json.dumps(p))


class PackageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.records = self.tmp / "records"
        EC.fixture_records(self.records)

    def build(self, d=None, phase="final", digests=EC.FIXTURE_DIGESTS, fixture=False, out=None):
        return EC.build(d or self.records, out or self.tmp / "out", phase, repo=REPO, digests=digests, fixture=fixture)

    def test_every_indicator_is_a_contract_record_with_a_classification(self):
        pkg, comp, problems = self.build()
        self.assertEqual(problems, [])
        recs = json.loads((pkg / "results/summary.json").read_text())["indicators"]
        names = {i["name"] for i in EC.CONTRACT["indicators"]}
        for r in recs:
            self.assertIn(r["name"], names)
            self.assertIn(r["classification"], EC.CLASSES)
            self.assertEqual(set(EC.CONTRACT["record_fields"]) - set(r), set())
            if r["classification"] in ("not_available", "not_applicable"):
                self.assertIsNone(r["value"])
        self.assertTrue(comp["complete"], comp)
        self.assertEqual(evidence.verify(pkg), [])

    def test_release_comes_from_the_verified_tag_when_the_stages_do_not_name_it(self):
        st = {"preflight": {}, "deploy": {}}
        self.assertEqual(EC.release_of({"identities": {"code": {"tag": "v0.8.0-rc.7"}}}, st), "v0.8.0-rc.7")
        self.assertEqual(EC.release_of({}, st), "unknown")

    def test_workload_facts_fill_the_dataset_the_dbt_version_and_the_fhir_counts(self):
        (self.records / "smoke/facts").mkdir(parents=True)
        (self.records / "smoke/facts/lakehouse.json").write_text(json.dumps(EC.workload_facts.parse([
            "Population: 500", "Seed: 42", "Running with dbt=1.12.5",
            "[success] synthea.Patient -> bronze.synthea_patient (556 rows, 0.4s)"])))
        pkg, _, problems = self.build()
        self.assertEqual(problems, [])
        recs = {r["name"]: r for r in json.loads((pkg / "results/summary.json").read_text())["indicators"]}
        self.assertEqual(recs["toolchain.dbt_version"]["value"], "1.12.5")
        self.assertEqual(recs["dataset.generator"]["value"], {"population_requested": 500, "seed": 42})
        self.assertEqual(recs["fhir.resources_by_type"]["value"], {"Patient": 556})
        doc = json.loads((pkg / "results/eef/cec.json").read_text())
        self.assertEqual(doc["dataset"]["seed"]["value"], 42)

    def test_layout_names_provider_release_campaign_and_deployment(self):
        pkg, _, _ = self.build()
        self.assertEqual(pkg.relative_to(self.tmp / "out").parts, ("aws", "v0.8.0-rc.1", "C1-smoke", "smoke-01011000-fixture"))
        for rel in ("manifest.json", "SHA256SUMS", "results/summary.json", "results/summary.csv", "results/summary.md",
                    "results/provenance.json", "results/environment.json", "results/contract.json"):
            self.assertTrue((pkg / rel).is_file(), rel)
        for cat in ("identity", "infrastructure", "orchestration", "data-quality", "performance", "security", "costs",
                    "cleanup", "audit"):
            self.assertTrue((pkg / "results" / cat / "indicators.json").is_file(), cat)

    def test_contract_and_classification_rules(self):
        with self.assertRaises(KeyError):
            EC.record("not.an.indicator", 1, "measured")
        with self.assertRaises(ValueError):
            EC.record("run.region", "us-east-1", "guessed")
        with self.assertRaises(ValueError):
            EC.record("run.region", "us-east-1", "not_available")
        tiers = {i["tier"] for i in EC.CONTRACT["indicators"]}
        self.assertEqual(tiers, {"c1-required", "c1-complementary", "c2", "c3", "future"})
        self.assertEqual(set(EC.CLASSES), {"measured", "estimated", "simulated", "not_available", "not_applicable",
                                           "inconclusive"})

    def test_fixture_is_simulated_and_never_complete(self):
        pkg, comp, _ = self.build(fixture=True)
        recs = json.loads((pkg / "results/summary.json").read_text())["indicators"]
        self.assertNotIn("measured", {r["classification"] for r in recs})
        self.assertFalse(comp["complete"])
        self.assertIn("FIXTURE", (pkg / "results/summary.md").read_text())
        self.assertIn("FIXTURE", (pkg / "LIMITATIONS.md").read_text())
        self.assertTrue(json.loads((pkg / "manifest.json").read_text())["facts"]["evidence.fixture"]["value"])

    def test_missing_records_are_not_available_and_make_it_incomplete(self):
        shutil.rmtree(self.records / "smoke")
        _, comp, problems = self.build()
        self.assertEqual(problems, [])
        self.assertFalse(comp["complete"])
        for gap in ("orchestration.executions", "steps.results", "quality.functional", "smart.key_writer"):
            self.assertIn(gap, comp["gaps"])

    def test_complementary_gaps_never_block(self):
        doc = json.loads((self.records / "smoke/steps/all.json").read_text())
        doc["dbt"] = []
        (self.records / "smoke/steps/all.json").write_text(json.dumps(doc))
        _, comp, _ = self.build()
        self.assertTrue(comp["complete"], comp)  # quality.dbt_summary is complementary

    def test_pre_cleanup_phase_leaves_cleanup_and_audit_pending(self):
        _, comp, _ = self.build(phase="pre-cleanup")
        self.assertFalse(comp["complete"])
        self.assertIn("audit.audited_clean", comp["pending_after_cleanup"])
        self.assertNotIn("audit.audited_clean", comp["gaps"])

    def test_sanitized_before_it_leaves(self):
        smoke = json.loads((self.records / "smoke/smoke.json").read_text())
        smoke["note"] = "role arn:aws:iam::" + ACCOUNT + ":role/pdr-x and key " + KEY
        (self.records / "smoke/smoke.json").write_text(json.dumps(smoke))
        pkg, _, _ = self.build()
        text = "".join(p.read_text() for p in pkg.rglob("*") if p.is_file())
        self.assertNotIn(ACCOUNT, text)
        self.assertNotIn(KEY, text)
        self.assertEqual(evidence.verify(pkg), [])

    def test_deployments_are_isolated_and_the_build_is_idempotent(self):
        other = self.tmp / "other"
        shutil.copytree(self.records, other)
        dep = json.loads((other / "deploy/deploy.json").read_text())
        dep["deployment_id"] = "smoke-01011100-another"
        (other / "deploy/deploy.json").write_text(json.dumps(dep))
        a, _, _ = self.build()
        b, _, _ = self.build(d=other)
        self.assertNotEqual(a, b)
        self.assertTrue(a.exists() and b.exists())
        first = (a / "SHA256SUMS").read_text()
        a2, _, _ = self.build()
        self.assertEqual((a2, (a2 / "SHA256SUMS").read_text()), (a, first))

    def test_tampering_is_detected(self):
        pkg, _, _ = self.build()
        (pkg / "results/summary.csv").write_text("edited\n")
        self.assertTrue(any("checksum mismatch" in e for e in evidence.verify(pkg)))

    def test_csv_and_markdown_cover_every_indicator(self):
        pkg, _, _ = self.build()
        recs = json.loads((pkg / "results/summary.json").read_text())["indicators"]
        rows = (pkg / "results/summary.csv").read_text().splitlines()
        self.assertEqual(len(rows), len(recs) + 1)
        md = (pkg / "results/summary.md").read_text()
        self.assertTrue(all(f"| {r['name']} |" in md for r in recs))


class StageIntegrationTest(unittest.TestCase):
    """The campaign controller's collection helpers: a failure is recorded, never fatal."""

    def ctx(self):
        from types import SimpleNamespace
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

        class Session:
            def __init__(self, logs):
                self.logs = logs

            def client(self, name, region_name=None):
                return self.logs
        return SimpleNamespace(out=tmp, record={}, clock=lambda: T0, session=Session(FakeLogs([], fail=True)))

    def test_a_collection_failure_is_recorded_and_the_stage_goes_on(self):
        from tools.lifecycle import campaign as K
        ctx = self.ctx()
        K.collect_execution(ctx, FakeSfn(HISTORY), "prepare", "arn", "pdr-smoke-x", 0)
        self.assertTrue((ctx.out / "orchestration/prepare.json").is_file())  # history collected
        self.assertFalse((ctx.out / "steps/prepare.json").exists())  # logs failed
        self.assertEqual(ctx.record["evidence_errors"], ["steps/prepare.json: RuntimeError", "facts/prepare.json: RuntimeError",
                                                           "exact/prepare.json: RuntimeError"])

    def test_the_committed_example_is_a_verified_fixture(self):
        pkg = ROOT / "docs/evidence/v0.8.0/evidence-collector/fixture-aws/v0.8.0-rc.1/C1-smoke/smoke-01011000-fixture"
        self.assertEqual(evidence.verify(pkg), [])
        manifest = json.loads((pkg / "manifest.json").read_text())
        self.assertTrue(manifest["facts"]["evidence.fixture"]["value"])
        self.assertFalse(manifest["facts"]["evidence.complete"]["value"])
        recs = json.loads((pkg / "results/summary.json").read_text())["indicators"]
        self.assertNotIn("measured", {r["classification"] for r in recs})

    def test_the_fixture_command_writes_a_verified_example(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.assertEqual(EC.main(["fixture", "--out", str(tmp)]), 0)


if __name__ == "__main__":
    unittest.main()
