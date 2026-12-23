"""The targeted tests of D-111 (tools/targeted): what counts as reached, clean, reproduced; and their workflow."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from tools.targeted import carin_repeat as C
from tools.targeted import export_interrupt as X

ROOT = Path(__file__).resolve().parents[1]
JOB = "a" * 32


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


class World:
    """A gateway, a FHIR server and a job store in memory; `lie` breaks one of the sources."""

    def __init__(self, hold: Path, clock: Clock, *, natural="before", lie="", url="http://fhir-server-provider:8080/fhir"):
        self.hold, self.clock, self.natural, self.lie, self.url = hold, clock, natural, lie, url
        self.stored = self.left = 0
        self.recorded = False
        self.late: float | None = None

    # the driver's docker
    def kill(self):
        pass

    def start(self):
        self.late = self.clock.t + 20 if self.stored and not self.recorded else None

    def logs(self, name, since):
        return "\n".join([X.JOB_STORED] * self.stored + ["password=hunter22 Bearer " + "b" * 30])

    def upstream_url(self):
        return self.url

    def versions(self):
        return {}

    # the driver's api
    def begin(self):
        arm = self.hold / "arm"
        point = arm.read_text() if arm.exists() else self.natural
        if self.lie != "never starts":
            self.stored, self.recorded = int(point != "before"), point == "after"
        if arm.exists() and self.lie != "no event":
            (self.hold / "events.jsonl").write_text(json.dumps({"event": "reached", "point": point}) + "\n")
        return f"http://gateway/$export-status/{JOB}"

    def poll(self, url):
        return (500 if self.lie == "rerun fails" else 200), {}

    def files(self):
        if self.lie == "cannot count":
            raise RuntimeError("the files on the FHIR server cannot be counted: HTTP 500")
        if self.late is not None and self.clock.t >= self.late:
            self.left, self.late = 2, None
        return self.left

    def remove_files(self):
        self.left = 0

    def up(self):
        return self.lie != "never up"

    def row(self, job):
        return {"state": "complete", "attempts": 2, "address_recorded": self.recorded}


class ExportInterruptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "hold").mkdir()

    def run_test(self, path="direct", repeats=1, natural=0, **world):
        clock = Clock()
        w = World(self.root / "hold", clock, **world)
        with redirect_stdout(io.StringIO()):
            code = X.Test(path, self.root / "out", self.root / "hold", w, w, w.row, clock).run(repeats, natural)
        return code, json.loads((self.root / "out/result.json").read_text())

    def test_each_point_is_reached_and_judged_by_what_it_leaves(self):
        code, doc = self.run_test()
        self.assertEqual(code, 1)
        self.assertEqual([(s["point"], s["landed"], s["status"], s["files_left"]) for s in doc["scenarios"]],
                         [("before", "before", "NOTHING TO CLEAN", 0), ("between", "between", "LEFTOVER", 2), ("after", "after", "CLEAN", 0)])
        self.assertIn("does not establish the cause", doc["caveat"])

    def test_files_that_appear_after_the_rerun_ended_are_seen(self):
        _, doc = self.run_test()
        s = doc["scenarios"][1]
        self.assertEqual(s["files_over_time"][0][1], 0)
        self.assertEqual((s["files_left"], s["files_after_test_removal"]), (2, 0))

    def test_a_point_that_was_not_reached_is_never_clean(self):
        for lie in ("no event", "never starts", "rerun fails", "cannot count"):
            with self.subTest(lie):
                code, doc = self.run_test(lie=lie)
                wrong = [s for s in doc["scenarios"] if s["point"] != "before" or lie != "never starts"]
                self.assertEqual((code, {s["status"] for s in wrong}), (2, {"INVALID"}))
                self.assertTrue(all(s["reason"] for s in wrong))

    def test_a_natural_kill_before_the_export_is_not_a_cleanup_that_passed(self):
        code, doc = self.run_test(repeats=0, natural=2)
        self.assertEqual((code, {s["status"] for s in doc["scenarios"]}), (0, {"NOTHING TO CLEAN"}))
        code, doc = self.run_natural("between")
        self.assertEqual((code, doc["scenarios"][0]["status"]), (1, "LEFTOVER"))

    def run_natural(self, landed: str):
        clock = Clock()
        w = World(self.root / "hold", clock, natural=landed)
        with redirect_stdout(io.StringIO()):
            code = X.Test("direct", self.root / "out", self.root / "hold", w, w, w.row, clock).run(0, 1)
        return code, json.loads((self.root / "out/result.json").read_text())

    def test_the_path_under_test_is_checked(self):
        for path, url in (("proxy", "http://fhir-server-provider:8080/fhir"), ("direct", "http://fhir-outage-proxy:8080/fhir")):
            with self.subTest(path), self.assertRaisesRegex(RuntimeError, "does not use the path"):
                self.run_test(path=path, url=url)
            self.assertIn("stopped", json.loads((self.root / "out/result.json").read_text())["outcome"])
        code, _ = self.run_test(path="proxy", url="http://fhir-outage-proxy:8080/fhir")
        self.assertEqual(code, 1)

    def test_a_gateway_that_is_not_up_stops_the_run(self):
        with self.assertRaisesRegex(RuntimeError, "not up"):
            self.run_test(lie="never up")

    def test_logs_are_kept_for_every_scenario_and_sanitized(self):
        self.run_test(lie="no event")
        logs = list((self.root / "out").glob("*/*.log"))
        self.assertEqual(len(logs), 6)
        self.assertFalse([p for p in logs if "hunter22" in p.read_text() or "b" * 30 in p.read_text()])


GATEWAY = '''
import sys, types
class Store:
    def set(self, job_id, **values): print("recorded", sorted(values), flush=True)
export_jobs = types.SimpleNamespace(JobStore=Store)
class Upstream:
    def request(self, method, path, *a, **k):
        print("sent", path, flush=True)
        return 202, {"Content-Location": "poll"}, b""
def main():
    Upstream().request("GET", "Group/x")
    Upstream().request("GET", "Group/x/$export?_type=Patient")
    Store().set("j", progress="p")
    Store().set("j", upstream_poll="poll")
    print("finished", flush=True)
'''


class HoldGatewayTest(unittest.TestCase):
    """The wrapper itself, in a process of its own, around a small gateway."""

    def held_at(self, point: str) -> tuple[str, str]:
        """Output of the armed start, killed once the point is announced; and of the start after it."""
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "gateway.py").write_text(GATEWAY)
            (root / "arm").write_text(point)
            cmd = [sys.executable, "-I", str(ROOT / "tools/targeted/hold_gateway.py")]
            env = {"PDR_HOLD_DIR": t, "PDR_HOLD_GATEWAY": str(root / "gateway.py")}
            p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, text=True)
            first = []
            for line in p.stdout:
                first.append(line)
                if '"reached"' in line:
                    break
            running = p.poll() is None
            p.kill()
            p.communicate()
            self.assertTrue(running or point == "never")
            second = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30).stdout
        return "".join(first), second

    def test_each_point_stops_where_it_says_and_only_once(self):
        for point, sent, recorded in (("before", False, False), ("between", True, False), ("after", True, True)):
            with self.subTest(point):
                first, second = self.held_at(point)
                self.assertIn(f'"point": "{point}"', first)
                self.assertEqual(("$export?" in first, "upstream_poll" in first, "finished" in first), (sent, recorded, False))
                self.assertIn("finished", second)
                self.assertNotIn("reached", second)

    def test_the_wrapped_names_exist_in_the_pinned_gateway(self):
        d = ROOT / ".upstream/fhir/gateway"
        if not d.is_dir():
            self.skipTest("upstream not fetched")
        text = (d / "gateway.py").read_text()
        self.assertIn("STORE.set(self.id, upstream_poll=poll)", text)
        self.assertRegex(text, r'"GET", f"Group/\{[^}]+\}/\$export\?')
        self.assertIn("import export_jobs", text)


class CarinRepeatTest(unittest.TestCase):
    STEP = """
import json, os, pathlib, sys, time
n = int(pathlib.Path("count").read_text()) + 1 if pathlib.Path("count").exists() else 1
pathlib.Path("count").write_text(str(n))
w = pathlib.Path("data/fhir_validation_carin-bb"); assert not w.exists(), "an earlier output was left"
assert not pathlib.Path("cache").exists(), "the package cache was left"
pathlib.Path("cache").mkdir(); (w / "input").mkdir(parents=True); (w / "input/a.json").write_text("{}")
(w / "validator.log").write_text("log password=hunter22")
pathlib.Path("results").mkdir(exist_ok=True)
if n == BAD:
    if MODE == "hang": time.sleep(60)
    pathlib.Path("hs_err_pid9.log").write_text("SIGSEGV"); print("Validator produced no output (exit 1); see x"); sys.exit(1)
(w / "summary.json").write_text("{}")
pathlib.Path("results/fhir-validate-carin.json").write_text(json.dumps({"exit_code": 0, "peak_rss_mb": 5}))
"""

    def repeat(self, bad=0, mode="exit", timeout="20"):
        with tempfile.TemporaryDirectory() as t:
            up = Path(t) / "up"
            up.mkdir()
            code = self.STEP.replace("BAD", str(bad)).replace("MODE", repr(mode))
            with redirect_stdout(io.StringIO()), mock.patch.object(C, "text", lambda *a: "x"):
                status = C.main(["--upstream", str(up), "--out", f"{t}/out", "--repeats", "3", "--timeout", timeout],
                                cmd=[sys.executable, "-c", code], cache=up / "cache")
            files = {p.relative_to(f"{t}/out").as_posix(): p.read_text() for p in Path(t, "out").rglob("*") if p.is_file()}
        return status, json.loads(files["result.json"]), files

    def test_no_failure_is_not_an_explanation(self):
        status, doc, files = self.repeat()
        self.assertEqual((status, [r["status"] for r in doc["runs"]]), (0, ["PASSED"] * 3))
        self.assertIn("stays unknown", doc["outcome"])
        self.assertEqual(len({r["inputs"]["sha256"] for r in doc["runs"]}), 1)
        self.assertNotIn("hunter22", "".join(files.values()))

    def test_one_failure_fails_the_run_and_the_others_still_run(self):
        status, doc, files = self.repeat(bad=2)
        self.assertEqual((status, [r["status"] for r in doc["runs"]]), (1, ["PASSED", "FAILED", "PASSED"]))
        self.assertEqual((doc["runs"][1]["validator_exit"], doc["plan"]["retries"]), (1, 0))
        self.assertTrue({"run-02/validator.log", "run-02/hs_err_pid9.log", "run-02/kernel.log", "run-02/step.log"} <= set(files))
        self.assertNotIn("run-03/hs_err_pid9.log", files)

    def test_a_hang_is_a_timeout_not_a_pass(self):
        status, doc, _ = self.repeat(bad=1, mode="hang", timeout="1.5")
        self.assertEqual((status, doc["runs"][0]["status"]), (1, "TIMEOUT"))

    def test_the_package_cache_is_only_emptied_on_a_ci_machine(self):
        with mock.patch.dict(C.os.environ, {"GITHUB_ACTIONS": ""}), self.assertRaisesRegex(SystemExit, "disposable CI machine"):
            C.main(["--upstream", "x", "--out", "y"])


class WorkflowTest(unittest.TestCase):
    """Once the owner has added the option: on request only, and the matrix as before without it."""

    def test_the_option_is_manual_and_leaves_the_matrix_alone(self):
        text = (ROOT / ".github/workflows/equivalence.yml").read_text()
        if "tools/targeted" not in text:
            self.skipTest("the workflow option is not pushed yet")
        self.assertNotIn("schedule:", text)
        self.assertNotIn("pull_request", text)
        self.assertRegex(text, r"(?s)targeted:.{0,200}default: none")
        self.assertEqual(text.count("contents: read"), 1)
        self.assertNotRegex(text, r"id-token|\{\{[^}]*secrets\.|: write")
        jobs = dict(re.findall(r"(?ms)^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)", text.split("\njobs:\n")[1]))
        off = "(inputs.targeted || 'none') == 'none'"
        self.assertIn(f"if: {off}", jobs["run"])
        self.assertIn(f"if: always() && {off}", jobs["compare"])
        for name, value in (("targeted-export", "export"), ("targeted-carin", "carin")):
            self.assertIn(f"if: inputs.targeted == '{value}'", jobs[name])
            self.assertEqual(jobs[name].count("timeout-minutes:"), 2)  # the test step ends first, so its evidence is uploaded
            self.assertIn("if: always()", jobs[name])


if __name__ == "__main__":
    unittest.main()
