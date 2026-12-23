"""A C1 run on AWS against the approved baseline (tools/contract/compare_aws.py, 0.8-104). The log lines are
made up from the approved values, in the forms the workload prints, then collected and published as in a
campaign: the comparison passes for them, and fails for every change. No cloud, no real record."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.contract import compare_aws as A
from tools.contract import compare_runs as C
from tools.evidence import collector
from tools.inputs import campaign as inputs
from tools.security import publication

APPROVED = json.loads(C.APPROVED.read_text())
E = APPROVED["exact"]
STEPS = {"prepare": ("seed", "pbm", "synthea"),
         "lakehouse-full-refresh": ("cdc-sync", "load-fhir", "load-pbm", "load-terminology", "views-check", "dbt-build", "dbt-coverage"),
         "smart-key-writer": ("fhir-clients",)}


def log_lines() -> dict[str, list[str]]:
    """{step: what the workload prints} for exactly the approved values."""
    g, t, cov, tot = E["generators"], E["tables"], E["dbt coverage"], E["dbt totals"]
    out: dict[str, list[str]] = {s: [] for own in STEPS.values() for s in own}
    out["seed"].append(f"Loaded: {g['legacy.member_rows']} member rows ({g['legacy.duplicate_members']} duplicates), {g['legacy.providers']} providers, "
                       f"{g['legacy.claims']} claims, {g['legacy.claim_lines']} claim lines ({g['legacy.orphan_claim_lines']} orphans), "
                       f"{g['legacy.prior_auths']} prior auths")
    out["pbm"].append(f"PBM feed: {g['pbm.cardholders']} cardholders ({{'a': 1}}), {g['pbm.pharmacies']} pharmacies, {g['pbm.claims']} claims")
    out["synthea"] += [f"Population: {g['synthea.population_requested']}", f"Seed: {g['synthea.seed']}", f"Location: {g['synthea.location']}",
                       f"(Synthea {g['synthea.version']}, reference date {g['synthea.reference_date']}, end date {g['synthea.end_date']})",
                       f"Records: total={g['synthea.patients_total']}, alive={g['synthea.patients_alive']}, dead={g['synthea.patients_deceased']}"]
    fhir = {f"bronze.fhir_{re.sub(r'(?<!^)(?=[A-Z])', '_', k).lower()}": k for k in E["fhir types"] if k[0] != "("}
    for table, rows in t.items():
        source = f"synthea.{fhir[table]}" if table in fhir else f"other.{table.split('.')[1]}"
        out["load-fhir" if table in fhir else "load-pbm"].append(f"[success] {source} -> {table} ({rows} rows, 1.0 s)")
    b = out["dbt-build"]
    b += [f"Running with dbt={g['dbt.version']}", f"Registered adapter: {g['dbt.adapter']}={g['dbt.adapter_version']}",
          (f"Found {g['dbt.models']} models, {g['dbt.data_tests']} data tests, {g['dbt.seeds']} seeds, {g['dbt.sources']} sources, "
          f"{g['dbt.macros']} macros, {g['dbt.unit_tests']} unit tests")]
    for i, (node, v) in enumerate(E["dbt nodes"].items(), 1):
        step, name = node.split(" ", 1)
        kind, result = v.split(": ")
        shown = f"WARN {E['dbt warnings'][name]}" if result == "WARN" else result if result == "PASS" else f"{result} created {kind}"
        out[step] += [f"21:00:00  {i} of 402 START {kind} {name} ..... [RUN]", f"21:00:01  {i} of 402 {shown} {name} ..... [{result} in 0.10s]"]
    b.append(f"Done. PASS={tot['pass']} WARN={tot['warn']} ERROR={tot['error']} SKIP={tot['skip']} NO-OP={tot['no_op']} REUSED=0 TOTAL={tot['total']}")
    out["dbt-coverage"] += [f"{x}  {cov[f'{x} models']}  {cov[f'{x} models_documented_pct']}%  {cov[f'{x} models_tested_pct']}%  {cov[f'{x} columns']}  "
                            f"{cov[f'{x} columns_documented_pct']}%  {cov[f'{x} columns_tested_pct']}%" for x in ("gold", "silver")]
    out["fhir-clients"].append(f"{g['smart.clients']} clients ({g['smart.provider_clients']} providers) written")
    return out


class AwsCase(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)

    def records(self, name="run-1", *, lines=None, dep="smoke-01010000-ab12", upstream=APPROVED["bound_conditions"]["upstream"],
                commit="a" * 40, edit=None) -> Path:
        """The stage records of a campaign, through the publication barrier, as downloaded."""
        lines, private, (version, sha) = lines or log_lines(), self.tmp / f"{name}-private", upstream.split(" ")
        docs = {"preflight/identity.json": {"candidate": "v0.8.0-rc.8", "commit": commit, "results": [
                    {"condition": "upstream pin", "ok": True, "detail": f"upstream.lock {version} {sha[:7]}, required {version} {sha[:7]}"}]},
                "deploy/deploy.json": {"deployment_id": dep, "outcome": "success"},
                "smoke/smoke.json": {"outcome": "success", "started_at": "2026-01-01T10:00:00Z", "inputs": {
                    "files": 8, "manifest_sha256": hashlib.sha256(inputs.manifest(inputs.lock())).hexdigest()}}}
        for i, (ex, steps) in enumerate(STEPS.items()):
            docs[f"smoke/orchestration/{ex}.json"] = {"status": "SUCCEEDED", "started_at": f"2026-01-01T1{i}:00:00Z", "retries": 0,
                                                      "tasks": [{"exit_codes": [0]} for _ in steps]}
            docs[f"smoke/steps/{ex}.json"] = {"steps": [{"step": s, "exit_code": 0, "seconds": 1.5 + i, "peak_rss_mb": 9} for s in steps]}
            docs[f"smoke/exact/{ex}.json"] = collector.workload_record(
                [json.dumps({"time": "t", "step": s, "stream": "stdout", "message": m}) for s in steps for m in lines[s]])
        if edit:
            edit(docs)
        for rel, doc in docs.items():
            (private / rel).parent.mkdir(parents=True, exist_ok=True)
            (private / rel).write_text(json.dumps(doc, indent=2) + "\n")
        publication.publish(private, self.tmp / name, {})
        return self.tmp / name

    def judge(self, *dirs: Path) -> dict:
        return A.compare([A.read_campaign(d, APPROVED) for d in dirs], APPROVED)

    def outcome(self, d: Path) -> dict:
        return self.judge(d)["runs"][0]


class EqualTest(AwsCase):
    def test_the_approved_values_collected_and_published_are_equal(self):
        doc = self.judge(self.records())
        self.assertEqual((doc["runs"][0]["problems"], doc["runs"][0]["differences_from_approved"]), ([], {}))
        self.assertTrue(doc["passed"])
        self.assertEqual({k: v for k, v in doc["runs"][0]["values_by_category"].items() if k != "conditions"},
                         {k: len(v) for k, v in E.items() if k != "conditions"})
        self.assertIn("NOT SHOWN EQUIVALENT", doc["not_shown"])

    def test_two_deployments_of_one_candidate(self):
        a, b = self.records("a"), self.records("b", dep="smoke-01020000-cd34")
        self.assertTrue(self.judge(a, b)["passed"])
        self.assertIn("two of the runs are the same deployment", self.judge(a, a)["pair_problems"])
        other = self.records("c", dep="smoke-01030000-ef56", commit="b" * 40)
        self.assertEqual(self.judge(a, other)["pair_problems"], ["the runs are not of one candidate"])
        self.assertFalse(self.judge(a, other)["passed"])

    def test_time_and_memory_are_listed_and_never_judged(self):
        def slower(docs):
            for ex in STEPS:
                for s in docs[f"smoke/steps/{ex}.json"]["steps"]:
                    s.update(seconds=9999, peak_rss_mb=9999)
        r = self.outcome(self.records(edit=slower))
        self.assertEqual((r["outcome"], r["observed"]["seed"]["seconds"]), ("equal", 9999))


class DifferentTest(AwsCase):
    def test_a_change_in_any_category_is_a_difference(self):
        changes = {"generators": ("synthea", "Seed: 42", "Seed: 43"), "tables": ("load-pbm", "(3269 rows", "(3268 rows"),
                   "fhir types": ("load-fhir", "(556 rows", "(557 rows"), "dbt totals": ("dbt-build", "PASS=396 WARN=6", "PASS=397 WARN=5"),
                   "dbt nodes": ("dbt-build", "sql view model", "sql table model"), "dbt warnings": ("dbt-build", "WARN 44 ", "WARN 45 "),
                   "dbt coverage": ("dbt-coverage", "25.5%", "25.4%")}
        for i, (category, (step, old, new)) in enumerate(changes.items()):
            with self.subTest(category):
                lines = log_lines()
                self.assertTrue(any(old in x for x in lines[step]))
                lines[step] = [x.replace(old, new) for x in lines[step]]
                r = self.outcome(self.records(f"r{i}", lines=lines))
                self.assertEqual(r["outcome"], "different", r["problems"])
                self.assertIn(category, r["differences_from_approved"])

    def test_every_single_node_is_held(self):
        run = A.read_campaign(self.records(), APPROVED)
        for node in E["dbt nodes"]:
            changed = copy.deepcopy(run["exact"])
            del changed["dbt nodes"][node]
            self.assertEqual(A.against(APPROVED, {"exact": changed}), {"dbt nodes": {node: [E["dbt nodes"][node], None]}})

    def test_an_added_node_is_a_difference(self):
        lines = log_lines()
        lines["dbt-build"] += ["1 of 1 START test new_one .. [RUN]", "1 of 1 PASS new_one .. [PASS in 0.1s]"]
        self.assertEqual(self.outcome(self.records(lines=lines))["differences_from_approved"],
                         {"dbt nodes": {"dbt-build new_one": [None, "test: PASS"]}})

    def test_another_upstream_version(self):
        r = self.outcome(self.records(upstream="v3.9.0 " + "7" * 40))
        self.assertEqual((r["outcome"], list(r["differences_from_approved"])), ("different", ["bound conditions"]))


class InconclusiveTest(AwsCase):
    """A run that cannot be judged is never equal, and never only different."""

    def test_missing_or_damaged_records(self):
        def drop(rel):
            return lambda docs: docs.pop(rel)

        def put(rel, **kv):
            return lambda docs: docs[rel].update(kv)

        def fewer(docs):
            docs["smoke/steps/prepare.json"]["steps"].pop()
        cases = {"no exact values": drop("smoke/exact/lakehouse-full-refresh.json"), "empty record": put("smoke/exact/prepare.json", lines_read=0),
                 "withheld": drop("smoke/smoke.json"), "failed run": put("smoke/smoke.json", outcome="failure"),
                 "collection error": put("smoke/smoke.json", evidence_errors=["exact/prepare.json: ThrottlingException"]),
                 "other inputs": put("smoke/smoke.json", inputs={"manifest_sha256": "0" * 64}), "no inputs": put("smoke/smoke.json", inputs={}),
                 "no upstream": put("preflight/identity.json", results=[]), "a retry": put("smoke/orchestration/prepare.json", retries=1),
                 "a task without its final line": fewer, "a failed state machine": put("smoke/orchestration/prepare.json", status="FAILED"),
                 "a failed task": put("smoke/orchestration/prepare.json", tasks=[{"exit_codes": [0]}, {"exit_codes": [1]}, {"exit_codes": [0]}]),
                 "another order": put("smoke/orchestration/prepare.json", started_at="2026-01-02T00:00:00Z")}
        for i, (name, edit) in enumerate(cases.items()):
            with self.subTest(name):
                doc = self.judge(self.records(f"r{i}", edit=edit))
                self.assertEqual(doc["runs"][0]["outcome"], "inconclusive")
                self.assertFalse(doc["passed"])

    def test_two_different_copies_of_a_record(self):
        d = self.records()
        for text, outcome in (((d / "smoke/smoke.json").read_text(), "equal"), ("{}", "inconclusive")):
            (d / "again/smoke").mkdir(parents=True, exist_ok=True)
            (d / "again/smoke/smoke.json").write_text(text)
            self.assertEqual(self.outcome(d)["outcome"], outcome)


class CommandTest(AwsCase):
    def run_it(self, *args) -> int:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return A.main([str(a) for a in args])

    def test_exit_codes_and_the_approved_file_is_never_written(self):
        before = C.APPROVED.read_bytes()
        good, bad = self.records("good"), self.records("bad", upstream="v3.9.0 " + "7" * 40)
        self.assertEqual(self.run_it("--out", self.tmp / "a.json", good), 0)
        self.assertEqual(self.run_it("--out", self.tmp / "b.json", bad), 1)
        for out in (self.tmp / "a.json", C.APPROVED):
            with self.assertRaises(SystemExit):
                self.run_it("--out", out, good)
        self.assertEqual(C.APPROVED.read_bytes(), before)

    def test_values_recovered_from_exported_logs_say_so(self):
        d = self.records(edit=lambda docs: [docs.pop(f"smoke/exact/{x}.json") for x in STEPS])
        logs = self.tmp / "logs"
        logs.mkdir()
        events = [{"timestamp": i, "message": json.dumps({"step": s, "message": m})}
                  for i, (s, m) in enumerate((s, m) for s, own in log_lines().items() for m in own)]
        (logs / "log-b.json").write_text(json.dumps({"events": events[::2]}))
        (logs / "log-a.json").write_text(json.dumps({"events": events[1::2]}))
        self.assertEqual(self.run_it("--out", self.tmp / "c.json", "--logs", logs, d), 0)
        self.assertEqual(json.loads((self.tmp / "c.json").read_text())["runs"][0]["values_from"], "recovered from logs")

    def test_a_proposal_is_not_a_baseline(self):
        with self.assertRaises(SystemExit):
            A.compare([], {**APPROVED, "status": "proposal"})


if __name__ == "__main__":
    unittest.main()
