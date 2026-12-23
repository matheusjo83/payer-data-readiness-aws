"""The C1 workload twice (tools/contract/pair.py) and its comparison (compare_runs.py), D-110: exact
values fail on any difference, observed ones never do, and no program approves a baseline. The log lines
and the shape of result.json are those of a real contract run (2026-12-22). No Docker."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from tools.contract import compare_runs as C
from tools.contract import pair as P

SEED = ["Loaded: 5094 member rows (94 duplicates), 300 providers, 25000 claims, 62795 claim lines (312 orphans), 3000 prior auths"]
FHIR = ["[success] synthea.Patient -> bronze.fhir_patient (556 rows, 1.0 s)",
        "[success] synthea.Claim -> bronze.fhir_claim (900 rows, 1.0 s)"]
DBT = ["21:20:06  11 of 5 START sql table model gold.load_reliability .............................. [RUN]",
       "21:20:06  12 of 5 OK created sql table model gold.load_reliability ..................... [OK in 0.18s]",
       "21:20:07  24 of 5 START seed file silver.first_name_nicknames .......................... [RUN]",
       "21:20:07  24 of 5 OK loaded seed file silver.first_name_nicknames ...................... [INSERT 29 in 0.21s]",
       "21:20:10  81 of 5 START test accepted_values_stg_pbm__members_gender__male__female__unknown .. [RUN]",
       "21:20:10  81 of 5 PASS accepted_values_stg_pbm__members_gender__male__female__unknown .. [PASS in 0.07s]",
       "21:20:14  163 of 5 START test not_null_stg_legacy__members_birth_date ..................... [RUN]",
       "21:20:14  163 of 5 WARN 44 not_null_stg_legacy__members_birth_date ..................... [WARN 44 in 0.08s]",
       "21:20:21  328 of 5 START unit_test member_xref::member_xref_birth_date_guard ........... [RUN]",
       "21:20:21  328 of 5 PASS member_xref::member_xref_birth_date_guard ...................... [PASS in 0.1s]",
       "21:20:26  Done. PASS=4 WARN=1 ERROR=0 SKIP=0 NO-OP=0 REUSED=0 TOTAL=5"]


def no_approved_file(case: unittest.TestCase) -> Path:
    """These tests judge made-up values: they must not depend on the repository's approved baseline."""
    path = case.root / "c1-expected.json"
    patch = mock.patch.object(C, "APPROVED", path)
    patch.start()
    case.addCleanup(patch.stop)
    return path


def write_run(d: Path, *, n: int = 1, fhir=FHIR, dbt=DBT, seconds=1.0, passed=True, image="sha256:a", network=None,
              mock_name="44unanef", cpu="4096") -> Path:
    d.mkdir(parents=True)
    for i, (step, lines) in enumerate((("seed", SEED), ("load-fhir", fhir), ("dbt-build", dbt)), 1):
        (d / f"task-{i:02d}-{step}.log").write_text("\n".join(lines) + "\n")
    (d / "contract.json").write_text(json.dumps({"cpu": cpu, "Resource": [mock_name, "arn:aws:iam::111111111111:role/b"]}))
    (d / "result.json").write_text(json.dumps({
        "schema": "pdr-contract-run/1", "passed": passed, "image_id": image, "commit": "c", "memory": "12g", "started_at": f"t{n}",
        "provenance": {"upstream": "v3.10.0 x", "input a": "1"},
        "environment": {"network": network or f"net{n}", "database cluster legacy": f"db{n}"},
        "tasks": [{"n": 1, "command": ["seed"], "exit_code": 0}, {"n": 2, "command": ["load-fhir"], "exit_code": 0}],
        "steps": {"steps": [{"step": "seed", "seconds": seconds, "peak_rss_mb": 10}], "dbt": []}}))
    return d


class CompareRunsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.count = Path(tmp.name), 0
        self.approved = no_approved_file(self)

    def compare(self, *extra, **second) -> tuple[int, dict]:
        """Run 1 as it is, run 2 with the given changes."""
        self.count += 1
        base = self.root / str(self.count)
        a, b = write_run(base / "run-1", n=1), write_run(base / "run-2", n=2, **second)
        with redirect_stdout(io.StringIO()):
            code = C.main([str(a), str(b), "--out", str(base / "out.json"), *map(str, extra)])
        return code, json.loads((base / "out.json").read_text())

    def test_equal_values_pass_whatever_the_times_and_mock_names(self):
        code, doc = self.compare(seconds=9.0, mock_name="gg1qyeo2")
        self.assertEqual((code, doc["identical"], doc["approved_baseline"]), (0, True, "none"))
        self.assertEqual(doc["observed"]["seed"]["seconds"], [1.0, 9.0])
        x = doc["exact"]
        self.assertEqual(x["tables"], {"bronze.fhir_patient": 556, "bronze.fhir_claim": 900})
        self.assertEqual(x["fhir types"], {"Patient": 556, "Claim": 900, "(all resources)": 1456, "(types)": 2})
        self.assertEqual(x["dbt totals"]["total"], 5)
        self.assertEqual(doc["dbt_nodes_by_kind_and_result"], {"seed file: OK": 1, "sql table model: OK": 1, "test: PASS": 1,
                                                               "test: WARN": 1, "unit_test: PASS": 1})
        self.assertIn("not approved", doc["status"])

    def test_each_kind_of_difference_fails_and_is_named(self):
        moved = [FHIR[0].replace("556", "557"), FHIR[1].replace("900", "899")]  # the total stays the same
        swapped = [x.replace("PASS member_xref", "FAIL 1 member_xref") for x in DBT]
        for change, category, name in (
                ({"fhir": moved}, "tables", "bronze.fhir_patient"), ({"fhir": moved}, "fhir types", "Claim"),
                ({"fhir": FHIR[:1]}, "fhir types", "Claim"),
                ({"dbt": swapped}, "dbt nodes", "dbt-build member_xref::member_xref_birth_date_guard"),
                ({"dbt": [x.replace("WARN 44", "WARN 45") for x in DBT]}, "dbt warnings", "not_null_stg_legacy__members_birth_date"),
                ({"image": "sha256:b"}, "conditions", "image id"), ({"cpu": "2048"}, "conditions", "contract sha256")):
            code, doc = self.compare(**change)
            self.assertEqual((code, doc["identical"]), (1, False), change)
            self.assertIn(name, doc["differences_between_runs"]["run-1 and run-2"][category])

    def test_failed_empty_or_shared_runs_fail(self):
        self.assertEqual(self.compare(passed=False)[0], 1)
        code, doc = self.compare(dbt=[])
        self.assertEqual(code, 1)
        self.assertIn("run-2: dbt nodes", doc["empty_categories"])
        code, doc = self.compare(network="net1")
        self.assertEqual((code, doc["identical"], len(doc["environment_problems"])), (1, True, 1))

    def test_one_run_is_never_identical(self):
        d = write_run(self.root / "only")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(C.main([str(d), "--out", str(self.root / "o.json")]), 1)

    def test_the_approved_baseline_is_enforced_and_never_written(self):
        _, doc = self.compare()
        approved = self.root / "approved.json"
        approved.write_text(json.dumps(doc))
        before = approved.read_bytes()
        code, again = self.compare("--approved", approved)
        self.assertEqual((code, again["approved_baseline"]), (0, "equal"))
        doc["exact"]["tables"]["bronze.fhir_patient"] = 555
        doc["exact"]["conditions"]["image id"] = "sha256:older"  # another build: not a result
        approved.write_text(json.dumps(doc))
        before = approved.read_bytes()
        code, again = self.compare("--approved", approved)
        self.assertEqual((code, again["approved_baseline"]), (1, "different"))
        self.assertEqual(again["differences_from_approved"], {"tables": {"bronze.fhir_patient": [555, 556]}})
        a = write_run(self.root / "w/run-1")
        for out in (approved, C.APPROVED):
            with self.assertRaises(SystemExit):
                C.main([str(a), "--approved", str(approved), "--out", str(out)])
        self.assertEqual(approved.read_bytes(), before)

    def test_an_approved_file_in_its_place_is_used_without_asking(self):
        _, doc = self.compare()
        self.approved.write_text(json.dumps(doc))
        code, again = self.compare()
        self.assertEqual((code, again["approved_baseline"]), (0, "equal"))
        doc["exact"]["fhir types"]["Patient"] += 1
        self.approved.write_text(json.dumps(doc))
        code, again = self.compare()
        self.assertEqual((code, again["approved_baseline"], again["passed"]), (1, "different", False))

    def test_a_difference_from_the_reference_run_is_listed_not_judged(self):
        ref = self.root / "facts.json"
        ref.write_text(json.dumps({"workload": {"loaded": [{"source": "synthea", "object": "Patient", "table": "bronze.fhir_patient",
                                                            "rows": 550}]}, "dbt": [{"total": 5}]}))
        code, doc = self.compare("--reference", ref)
        self.assertEqual(code, 0)
        self.assertEqual(doc["differences_from_reference"]["tables"]["bronze.fhir_patient"], [550, 556])


class WorkflowTest(unittest.TestCase):
    def test_the_pair_runs_only_on_request_and_nothing_runs_on_a_schedule(self):
        workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
        for p in sorted(workflows.glob("*.yml")):
            text = p.read_text()
            self.assertNotRegex(text, r"(?m)^\s*schedule:", p.name)
            uses = [x for x in text.split("\n      - ") if "tools/contract/pair.py" in x]
            if uses:
                self.assertEqual((p.name, len(uses)), ("images.yml", 1))
                self.assertIn("if: matrix.arch == 'amd64' && inputs.c1_contract\n", uses[0])
                self.assertRegex(text, r"c1_contract:\n(        .*\n)*        default: false\n")
                self.assertNotIn("pull_request", text)


class PairTest(unittest.TestCase):
    """Two separate processes on one image ID, nothing left between them, everything kept."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        no_approved_file(self)
        self.images = self.root / "images.json"
        self.images.write_text(json.dumps({"images": {"pdr-pipeline": {"image_id": "sha256:a"}}}))
        self.started: list[list[str]] = []

    def pair(self, *, fail_on=0, left=(), built="sha256:a", interrupt=0, sanitizer=0):
        real = P.subprocess.run

        def docker(*args, **kw):
            text = built if args[0] == "image" else "\n".join(left) if args[0] == "ps" else ""
            return mock.Mock(stdout=text + "\n")

        def run(cmd, **kw):
            if cmd[1].endswith("sanitize.py") and len(self.started) == sanitizer > 0:
                raise P.subprocess.CalledProcessError(1, cmd)
            if not cmd[1].endswith("run.py"):
                return real(cmd, **kw)
            self.started.append(cmd)
            n = len(self.started)
            write_run(Path(cmd[cmd.index("--out") + 1]), n=n)
            if n == interrupt:
                raise KeyboardInterrupt
            return mock.Mock(returncode=int(n == fail_on))

        with mock.patch.object(P.contract_run, "docker", docker), mock.patch.object(P.subprocess, "run", run), \
                mock.patch.object(P.contract_run, "provenance", lambda: {"input a": "1", "tool terraform": "1"}), \
                mock.patch.object(P.contract_run, "commit", lambda: "c0"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return P.main(["--out", str(self.root / "out"), "--images", str(self.images)])

    def kept(self) -> tuple[dict, set]:
        """pair.json and the kept files, every one matching SHA256SUMS and free of ARNs."""
        out = self.root / "out"
        sums = {name: digest for digest, name in (x.split("  ") for x in (out / "SHA256SUMS").read_text().splitlines())}
        files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} - {"SHA256SUMS"}
        self.assertEqual(set(sums), files)
        for name, digest in sums.items():
            data = (out / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, name)
            self.assertNotIn(b"arn:aws:iam", data, name)
        return json.loads((out / "pair.json").read_text()), files

    def test_both_runs_use_the_built_image_and_are_kept_with_checksums(self):
        self.assertEqual(self.pair(), 0)
        self.assertEqual([c[c.index("--image") + 1] for c in self.started], ["sha256:a", "sha256:a"])
        record, files = self.kept()
        self.assertEqual((record["outcome"], record["commit"], record["image_id"], record["provenance"]["tool terraform"]),
                         ("equal", "c0", "sha256:a", "1"))
        self.assertTrue({"run-1/result.json", "run-2/result.json", "run-1/contract.json", "comparison.json",
                         "run-2/task-03-dbt-build.log"} <= files)

    def test_whichever_run_fails_everything_done_is_kept(self):
        for n in (1, 2):
            with self.subTest(n), tempfile.TemporaryDirectory() as t:
                self.root, self.started = Path(t), []
                self.assertEqual(self.pair(fail_on=n), 1)
                record, files = self.kept()
                self.assertEqual(record["outcome"], f"run {n} failed: nothing is compared")
                self.assertEqual([r["exit_code"] for r in record["runs"]], [0] * (n - 1) + [1])
                self.assertTrue({f"run-{i}/result.json" for i in range(1, n + 1)} <= files)
                self.assertNotIn("comparison.json", files)

    def test_an_interrupted_second_run_keeps_both(self):
        with self.assertRaises(KeyboardInterrupt):
            self.pair(interrupt=2)
        record, files = self.kept()
        self.assertIn("KeyboardInterrupt", record["outcome"])
        self.assertTrue({"run-1/result.json", "run-2/task-01-seed.log"} <= files)

    def test_if_the_sanitizer_fails_nothing_unsanitized_is_published(self):
        with self.assertRaises(P.subprocess.CalledProcessError):
            self.pair(sanitizer=1)
        record, files = self.kept()  # the state published before run 1
        self.assertEqual((files, record["runs"][0]["exit_code"]), ({"pair.json", "sanitize.json"}, None))
        self.assertTrue((self.root / "out.work/run-1/result.json").is_file())

    def test_another_image_or_leftovers_refuse(self):
        with self.assertRaisesRegex(SystemExit, "the build described"):
            self.pair(built="sha256:other")
        self.assertIn("the build described", self.kept()[0]["outcome"])
        for name in ("out", "out.work"):
            shutil.rmtree(self.root / name)
        with self.assertRaisesRegex(SystemExit, "of another run exist"):
            self.pair(left=("c1",))
        self.assertEqual(self.started, [])


class PartialRunTest(unittest.TestCase):
    """tools/contract/run.py leaves result.json whatever stops it."""

    def run_main(self, root: Path, start):
        R = P.contract_run

        class Fake(R.Run):
            def __init__(self, *a):
                super().__init__(*a)
                self.passwords, self.tasks = {"legacy": "s3cret"}, [{"n": 1, "command": ["seed"], "exit_code": 0}]

        Fake.start = start
        with mock.patch.object(R, "Run", Fake), mock.patch.object(R.render, "render", lambda: {"tasks": {}, "databases": {}}), \
                mock.patch.object(R, "docker", lambda *a, **k: mock.Mock(stdout="sha256:a\n", stderr="")), \
                mock.patch.object(R, "provenance", lambda: {"input a": "1"}), redirect_stdout(io.StringIO()):
            R.main(["--out", str(root / "run")])

    def test_a_crash_keeps_identity_cause_and_finished_tasks_without_the_password(self):
        def start(self):
            raise SystemExit("docker exec failed: PASSWORD 's3cret'")

        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SystemExit):
                self.run_main(Path(t), start)
            doc = json.loads((Path(t) / "run/result.json").read_text())
        self.assertEqual((doc["passed"], doc["image_id"], doc["provenance"], len(doc["tasks"])), (False, "sha256:a", {"input a": "1"}, 1))
        self.assertIn("docker exec failed", doc["stopped_by"])
        self.assertNotIn("s3cret", json.dumps(doc))
        self.assertTrue(doc["commit"])


if __name__ == "__main__":
    unittest.main()
