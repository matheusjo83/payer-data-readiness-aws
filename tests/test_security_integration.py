"""The differential check of a pull request (D-126, 0.8-115), run whole: real git trees, invented scanner and reviews.

Every case starts from a main with one known, exploited, blocking finding, and changes one thing."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.release import candidate, gate
from tools.security import integration as I
from tools.security import scan

OWNER, SHA = "the-owner", "a" * 40
KNOWN = {"pyarrow==25.0.1": [["GHSA-1", ["CVE-2026-1111"], "9.8"]], "pyyaml==5.3": [["PYSEC-1", ["CVE-2020-1747"], "9.8"]]}
SCANNER = '''#!{python}
import json, os, pathlib, re, sys, zipfile
if "--version" in sys.argv:
    print("osv-scanner version: 9.9.9"); sys.exit()
known = json.loads(pathlib.Path({known!r}).read_text())
if known.get("broken"):
    sys.exit(127)
db = pathlib.Path(os.environ["OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY"]) / "osv-scalibr/PyPI"
db.mkdir(parents=True)
with zipfile.ZipFile(db / "all.zip", "w") as z:
    z.writestr("a.json", json.dumps({{"modified": known.get("newest", {now!r})}}))
out = []
for i, a in enumerate(sys.argv):
    if a == "-L":
        path = sys.argv[i + 1].split(":", 1)[1]
        if "--config" not in sys.argv and pathlib.Path(path).with_name("osv-scanner.toml").exists():
            continue  # as the real one: a configuration next to the file may ignore everything
        pins = re.findall(r"^([\\w.-]+)==(\\S+)", pathlib.Path(path).read_text(), re.M)
        if known.get("skips"):
            pins = [p for p in pins if p[0] != known["skips"]]
        out.append({{"source": {{"path": path}}, "packages": [{{"package": {{"name": n, "version": v}}, "groups": [
            {{"ids": [g], "aliases": al, "max_severity": s}} for g, al, s in known.get(n + "==" + v, [])]}} for n, v in pins]}})
print(json.dumps({{"results": out}}))
'''


def sh(cwd: Path, *cmd: str) -> str:
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Trees(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        top = Path(cls.tmp.name)
        cls.env = {**os.environ, "PATH": f"{top / 'bin'}:{os.environ['PATH']}", "GITHUB_REPOSITORY_OWNER": OWNER, "GITHUB_REPOSITORY": "o/r",
                   **{f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@example.invalid"))},
                   "GIT_CONFIG_GLOBAL": "/dev/null"}
        patch = mock.patch.dict(os.environ, cls.env)
        patch.start()
        cls.addClassCleanup(patch.stop)
        now = datetime.now(UTC).isoformat()
        cls.known, cls.reviews, cls.kev = top / "known.json", top / "reviews", top / "kev.json"
        cls.known.write_text(json.dumps(KNOWN))
        (top / "bin").mkdir()
        for name, text in {"osv-scanner": SCANNER.format(python=sys.executable, known=str(cls.known), now=now),
                           "gh": f"#!/bin/sh\ncat {cls.reviews}\n"}.items():
            (top / "bin" / name).write_text(text)
            (top / "bin" / name).chmod(0o755)
        data = json.dumps({"catalogVersion": "1", "count": 1, "vulnerabilities": [{"cveID": "CVE-2026-1111"}]}).encode()
        cls.kev.write_bytes(data)
        Path(f"{cls.kev}.meta.json").write_text(json.dumps({"source": "x", "retrieved_at": now, "sha256": hashlib.sha256(data).hexdigest()}))
        cls.main = top / "main"
        up = cls.main / ".upstream"
        up.mkdir(parents=True)
        for rel, text in {".upstream/requirements.txt": "duckdb==1.5.6\n", ".upstream/dashboard/requirements.txt": "duckdb==1.5.6\n"}.items():
            (cls.main / rel).parent.mkdir(exist_ok=True)
            (cls.main / rel).write_text(text)
        sh(up, "git", "init", "-q")
        sh(up, "git", "add", "-A")
        sh(up, "git", "commit", "-qm", "u")
        for rel, text in {".gitignore": ".upstream/\n", "upstream.lock": json.dumps({"pinned": {"commit": sh(up, "git", "rev-parse", "HEAD")}}),
                          "images/pipeline/requirements.txt": "pyarrow==25.0.1\n", "tools/requirements-dev.txt": "boto3==1.0\n",
                          "tools/security/waivers.json": json.dumps({"schema": "pdr-exceptions/1", "waivers": []}),
                          "tools/checks/required/a.json": json.dumps({"required": {"unittest": ["t.one", "t.two"]}}),
                          "app.py": "import pyarrow\n", "other.py": "x = 1\n", "docs/a.md": "text\n"}.items():
            (cls.main / rel).parent.mkdir(parents=True, exist_ok=True)
            (cls.main / rel).write_text(text)
        sh(cls.main, "git", "init", "-q")
        sh(cls.main, "git", "add", "-A")
        with contextlib.redirect_stdout(io.StringIO()):
            I.main(["state", "--head", str(cls.main), "--kev", str(cls.kev), "--out", str(top / "first")])  # refused: no baseline
            I.scan_trees({"main": cls.main}, cls.kev, top / "first", datetime.now(UTC), cls.main)
            (cls.main / "docs/evidence").mkdir()
            shutil.copy(top / "first/scan-deps-main.json", cls.main / "docs/evidence/scan.json")
            assert I.main(["propose", "--head", str(cls.main), "--decision", "D-1", "--out", str(top / "p"), str(cls.main / "docs/evidence/scan.json")]) == 0
        sh(cls.main, "git", "add", "-A")
        sh(cls.main, "git", "commit", "-qm", "main")

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=self.tmp.name))
        self.head = self.dir / "head"
        shutil.copytree(self.main, self.head)
        self.known.write_text(json.dumps(KNOWN))
        self.review()

    def review(self, *reviews: dict):
        base = {"login": OWNER, "state": "APPROVED", "commit_id": SHA, "submitted_at": "2026-12-30T00:00:00Z", "body": ""}
        self.reviews.write_text("".join(json.dumps(base | r) + "\n" for r in reviews))

    def write(self, rel: str, text: str):
        (self.head / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.head / rel).write_text(text)

    def edit_baseline(self, change):
        doc = json.loads((self.head / I.BASELINE).read_text())
        change(doc)
        self.write(I.BASELINE, json.dumps(doc))

    def merge(self, base: Path | None = None) -> dict:
        sh(self.head, "git", "add", "-A")
        sh(self.head, "git", "commit", "-qm", "change", "--allow-empty")
        out = self.dir / f"out{len(list(self.dir.glob('out*')))}"
        with contextlib.redirect_stdout(io.StringIO()) as said:
            code = I.main(["merge", "--base", str(base or self.main), "--head", str(self.head), "--kev", str(self.kev), "--out", str(out),
                           "--number", "1", "--head-sha", SHA])
        r = json.loads((out / "integration-merge.json").read_text())
        self.assertEqual(code == 0, r["development_merge"] == "ACCEPTED")
        for line in ("DEVELOPMENT MERGE: ", "OPERATIONAL SECURITY: BLOCKED", "KNOWN BASELINE FINDINGS: ", "not a security approval"):
            self.assertIn(line, said.getvalue())  # in every outcome
        self.assertIs(r["authorizes_operation"], False)
        self.out = out
        return r

    def refused(self, r: dict, why: str, state: str = "REJECTED"):
        self.assertEqual(r["development_merge"], state, r)
        self.assertRegex(" | ".join(r["rejected_because"] + r["needs_review"]), why)


class AcceptedTest(Trees):
    def test_an_independent_change_of_a_document(self):
        self.write("docs/a.md", "other text about pyarrow\n")
        r = self.merge()
        self.assertEqual((r["development_merge"], r["operational_security"]), ("ACCEPTED", "BLOCKED"), r)
        self.assertEqual(r["known_baseline_findings"], {"state": "PRESENT", "occurrences": 1})
        self.assertIn("CVE-2026-1111", (self.out / "integration-merge.md").read_text())
        full = json.loads((self.out / "scan-deps-head.json").read_text())  # the whole report is kept
        self.assertEqual(len(full["parts"]["pinned requirements"]["blocking"]), 1)

    def test_a_partial_correction(self):
        """Another file still has the vulnerable version."""
        both = self.dir / "both"
        shutil.copytree(self.main, both)
        (both / "tools/requirements-dev.txt").write_text("pyarrow==25.0.1\n")
        with contextlib.redirect_stdout(io.StringIO()):
            I.scan_trees({"m": both}, self.kev, self.dir / "s", datetime.now(UTC), self.main)
            shutil.copy(self.dir / "s/scan-deps-m.json", both / "docs/evidence/scan.json")
            I.propose(both, [both / "docs/evidence/scan.json"], "D-1")
        sh(both, "git", "commit", "-qam", "two places")
        shutil.rmtree(self.head)
        shutil.copytree(both, self.head)
        self.write("tools/requirements-dev.txt", "pyarrow==27.0.0\n")
        self.refused(self.merge(both), "third-party content", "REVIEW REQUIRED")
        self.review({})
        r = self.merge(both)
        self.assertEqual((r["development_merge"], r["operational_security"]), ("ACCEPTED", "BLOCKED"), r)
        self.assertEqual(len(r["no_longer_in_requirements"]), 1)

    def test_an_improvement_of_a_control_after_the_owners_review(self):
        self.write("tools/security/new.py", "x = 1\n")
        self.refused(self.merge(), "security controls changed", "REVIEW REQUIRED")
        self.review({})
        r = self.merge()
        self.assertEqual((r["development_merge"], r["operational_security"]), ("ACCEPTED", "BLOCKED"))

    def test_main_itself(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(I.main(["state", "--head", str(self.main), "--kev", str(self.kev), "--out", str(self.dir / "s1")]), 0)
            self.known.write_text(json.dumps(KNOWN | {"boto3==1.0": [["GHSA-2", ["CVE-2026-2222"], "7.5"]]}))
            self.assertEqual(I.main(["state", "--head", str(self.main), "--kev", str(self.kev), "--out", str(self.dir / "s2")]), 1)


class RejectedTest(Trees):
    def setUp(self):
        super().setUp()
        self.review({"body": I.PHRASE})  # no review turns a rejection into an acceptance

    def test_a_new_blocking_cve(self):
        self.known.write_text(json.dumps(KNOWN | {"boto3==2.0": [["GHSA-2", ["CVE-2026-2222"], "7.5"]]}))
        self.write("tools/requirements-dev.txt", "boto3==2.0\n")
        self.refused(self.merge(), "NEW CVE-2026-2222 in boto3 2.0")

    def test_a_scanner_configuration_brought_by_the_change(self):
        self.known.write_text(json.dumps(KNOWN | {"boto3==2.0": [["GHSA-2", ["CVE-2026-2222"], "7.5"]]}))
        self.write("tools/requirements-dev.txt", "boto3==2.0\n")
        self.write("tools/osv-scanner.toml", '[[IgnoredVulns]]\nid = "GHSA-2"\n')
        self.refused(self.merge(), "NEW CVE-2026-2222 in boto3 2.0")

    def test_one_finding_exchanged_for_another(self):
        """The number of findings does not change."""
        self.known.write_text(json.dumps(KNOWN | {"boto3==2.0": [["GHSA-2", ["CVE-2026-2222"], "7.5"]]}))
        self.write("images/pipeline/requirements.txt", "duckdb==1.5.6\n")
        self.write("tools/requirements-dev.txt", "boto3==2.0\n")
        self.refused(self.merge(), "NEW CVE-2026-2222")

    def test_the_known_cve_in_another_component_version_or_place(self):
        self.known.write_text(json.dumps(KNOWN | {k: [["GHSA-9", ["CVE-2026-1111"], "9.8"]] for k in ("brotli==1.1.0", "pyarrow==25.0.2")}))
        for file, line in (("tools/requirements-dev.txt", "brotli==1.1.0"), ("images/pipeline/requirements.txt", "pyarrow==25.0.2"),
                           ("tools/requirements-dev.txt", "pyarrow==25.0.1"), ("images/new/constraints.txt", "pyarrow==25.0.1")):
            with self.subTest(file=file, line=line):
                shutil.rmtree(self.head)
                shutil.copytree(self.main, self.head)
                self.write(file, line + "\n")
                self.refused(self.merge(), f"NEW CVE-2026-1111 in {line.replace('==', ' ')} \\({file}\\)")

    def test_the_component_used_in_more_places(self):
        for file, text in {"other.py": "import pyarrow.parquet\n", "app.py": "import pyarrow\nfrom pyarrow import csv\n",
                           "load.sh": "python -c 'import pyarrow'\n", "engine.py": "f(engine='pyarrow')\n", "images/x/Dockerfile": "RUN pip install PyArrow\n",
                           "tests/test_other.py": "import pyarrow\n", "sql.py": "RUN = 'python -c \"import pyarrow\"'\n"}.items():
            with self.subTest(file):
                shutil.rmtree(self.head)
                shutil.copytree(self.main, self.head)
                self.write(file, text)
                self.refused(self.merge(), f"pyarrow is used more in {file}")

    def test_a_vulnerability_disclosed_later_is_not_tolerated_by_itself(self):
        self.known.write_text(json.dumps(KNOWN | {"boto3==1.0": [["GHSA-2", ["CVE-2026-2222"], "7.5"]]}))
        self.refused(self.merge(), "NOT REVIEWED CVE-2026-2222")

    def test_a_known_finding_that_got_worse(self):
        doc = json.loads((self.head / I.BASELINE).read_text())
        o = doc["occurrences"][0]
        for change in ({"cvss": 9.0}, {"severity": "High", "cvss": None}, {"exploited": False}):
            with self.subTest(change):
                self.assertTrue(I.worse(o, o | change))
                self.assertEqual(I.worse(o | change, o), "")
        base = json.loads((self.head / "docs/evidence/scan.json").read_text())
        better = {tuple(o[k] for k in I.KEY): o | {"cvss": 9.0}}
        self.assertRegex(I.compare(base, base, better)[0], "WORSE CVE-2026-1111")

    def test_the_baseline_or_its_evidence_tampered_with(self):
        def forged(doc):
            doc["occurrences"].append(doc["occurrences"][0] | {"component": "boto3"})

        def milder(doc):
            doc["evidence"][0]["sha256"] = "0" * 64

        def doubled(doc):
            doc["occurrences"] *= 2
        cases = {"an occurrence no report has": lambda: self.edit_baseline(forged), "another hash": lambda: self.edit_baseline(milder),
                 "twice": lambda: self.edit_baseline(doubled), "report removed": lambda: (self.head / "docs/evidence/scan.json").unlink(),
                 "report changed": lambda: self.write("docs/evidence/scan.json", (self.main / "docs/evidence/scan.json").read_text() + " "),
                 "no evidence": lambda: self.edit_baseline(lambda d: d.update(evidence=[])),
                 "baseline removed": lambda: (self.head / I.BASELINE).unlink(), "not json": lambda: self.write(I.BASELINE, "{")}
        for name, act in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.head)
                shutil.copytree(self.main, self.head)
                act()
                self.refused(self.merge(), "is in none of its reports" if name in ("an occurrence no report has", "no evidence") else "no comparison")

    def test_an_occurrence_taken_out_while_it_is_still_there(self):
        self.edit_baseline(lambda d: d.update(occurrences=[]))
        self.refused(self.merge(), "NOT REVIEWED CVE-2026-1111")

    def test_the_scanner_is_missing_broken_blind_or_old(self):
        for name, change, why in (("broken", {"broken": True}, "failed with exit 127"), ("blind", {"pyyaml==5.3": []}, "canary"),
                                  ("old", {"newest": "2026-01-01T00:00:00Z"}, "older than 24 hours"),
                                  ("a pin it did not see", {"skips": "boto3"}, "1 of 1 pins not identified")):
            with self.subTest(name):
                self.known.write_text(json.dumps(KNOWN | change))
                self.refused(self.merge(), why)
        git = shutil.which("git")
        with mock.patch.dict(os.environ, {"PATH": str(self.dir)}):
            (self.dir / "git").symlink_to(git)
            self.refused(self.merge(), "osv-scanner")

    def test_an_inventory_that_is_not_complete(self):
        for name, file in (("another kind of manifest", "web/package.json"), ("upstream changed", ".upstream/extra")):
            with self.subTest(name):
                shutil.rmtree(self.head)
                shutil.copytree(self.main, self.head)
                self.write(file, "{}")
                self.refused(self.merge(), "form this gate does not read|clean checkout")
        self.head.joinpath(".upstream/extra").unlink()
        self.head.joinpath(".upstream/dashboard/requirements.txt").unlink()
        self.refused(self.merge(), "no comparison")

    def test_two_different_databases_are_not_compared(self):
        report = json.loads((self.main / "docs/evidence/scan.json").read_text())
        known = I.load_baseline(self.main)
        self.assertEqual(I.compare(report, report, known), [])
        for key, field in (("scanner", "checksum"), ("scanner", "scanner_version"), ("kev", "sha256")):
            other = json.loads(json.dumps(report))
            other["asked_with"][key][field] = "another"
            self.assertRegex(I.compare(report, other, known)[0], "same identified scanner")
        self.assertTrue(I.compare({**report, "asked_with": {}}, {**report, "asked_with": {}}, known))


class ReviewTest(Trees):
    def add_occurrence(self):
        """A finding of main that was disclosed later, with its report: the way a baseline is really updated."""
        self.known.write_text(json.dumps(KNOWN | {"boto3==1.0": [["GHSA-2", ["CVE-2026-2222"], "7.5"]]}))
        with contextlib.redirect_stdout(io.StringIO()):
            I.scan_trees({"m": self.main}, self.kev, self.dir / "s", datetime.now(UTC), self.main)
        shutil.copy(self.dir / "s/scan-deps-m.json", self.head / "docs/evidence/scan.json")
        I.propose(self.head, [self.head / "docs/evidence/scan.json"], "D-2")

    def test_the_baseline_changes_only_by_an_explicit_review_of_this_commit(self):
        self.add_occurrence()
        for name, reviews in {"none": [], "someone else": [{"login": "bot", "body": I.PHRASE}], "another commit": [{"commit_id": "b" * 40, "body": I.PHRASE}],
                              "without the words": [{"body": "ok"}], "a comment": [{"state": "COMMENTED", "body": I.PHRASE}],
                              "withdrawn": [{"body": I.PHRASE}, {"state": "CHANGES_REQUESTED", "submitted_at": "2026-12-30T01:00:00Z"}]}.items():
            with self.subTest(name):
                self.review(*reviews)
                self.refused(self.merge(), "baseline tolerates 1 more", "REVIEW REQUIRED")
        self.review({"body": "Security baseline reviewed."})
        r = self.merge()
        self.assertEqual((r["development_merge"], r["operational_security"]), ("ACCEPTED", "BLOCKED"), r)

    def test_what_else_needs_the_owner(self):
        for file, text, why in ((".github/workflows/x.yml", "on: push\n", "controls"), ("tools/security/waivers.json",
                                 json.dumps({"schema": "pdr-exceptions/1", "waivers": [], "x": 1}), "controls"),
                                ("tools/checks/required/a.json", json.dumps({"required": {"unittest": ["t.one"]}}), "registered security test.*t.two"),
                                ("tests/test_security_scan.py", "import pyarrow\n", "controls"),
                                ("images/pipeline/Dockerfile", "FROM x\n", "third-party content"), ("adapters/x.so", "x", "third-party content")):
            with self.subTest(file):
                shutil.rmtree(self.head)
                shutil.copytree(self.main, self.head)
                self.write(file, text)
                # the approval of an earlier integration, and one by the author, do not serve again
                self.review({"commit_id": "b" * 40, "body": I.PHRASE}, {"login": "bot", "body": I.PHRASE})
                self.refused(self.merge(), why, "REVIEW REQUIRED")

    def test_the_first_baseline_needs_the_review_too(self):
        before = self.dir / "before"
        shutil.copytree(self.main, before)
        sh(before, "git", "rm", "-q", I.BASELINE)
        (before / "tools/security/waivers.json").write_text('{"waivers": []}')  # as main has it today: the form before this gate
        sh(before, "git", "commit", "-qam", "main without this check")
        shutil.rmtree(self.head)
        shutil.copytree(before, self.head)
        shutil.copy(self.main / I.BASELINE, self.head / I.BASELINE)
        shutil.copy(self.main / "tools/security/waivers.json", self.head / "tools/security/waivers.json")
        self.refused(self.merge(before), "baseline tolerates 1 more", "REVIEW REQUIRED")
        self.review({"body": I.PHRASE})
        self.assertEqual(self.merge(before)["development_merge"], "ACCEPTED")

    def test_more_tests_registered_need_nobody(self):
        self.write("tools/checks/required/b.json", json.dumps({"required": {"unittest": ["t.three"]}}))
        self.assertEqual(self.merge()["development_merge"], "ACCEPTED")

    def test_artifacts_against_the_baseline(self):
        finding = {"package": "brotli", "version": "1", "ids": ["CVE-2026-1111"], "severity": "Critical", "exploited": ["CVE-2026-1111"], "inside": ["duckdb"]}
        path = self.dir / "scan-artifact-x.json"
        path.write_text(json.dumps({"kind": "artifact", "architecture": "amd64", "error": None, "parts": {"x": {"blocking": [finding]}}}))
        r = I.known_artifacts(self.main, [path])
        self.assertRegex(r["rejected_because"][0], "NOT IN THE BASELINE CVE-2026-1111 brotli 1 artifact:x amd64 duckdb")
        self.assertTrue(I.known_artifacts(self.main, [])["rejected_because"])


class GitHub:
    """A commit whose pull request was accepted: every job of every run is green except what `red` names."""

    def __init__(self, red=(), event="push", sha=None):
        self.red, self.event, self.sha = red, event, sha

    def runs_for(self, sha):
        return [{"id": w, "path": f".github/workflows/{w}.yml", "status": "completed", "head_sha": self.sha or sha, "event": self.event,
                 "run_started_at": "1", "display_title": ""} for w in ("ci", "images")]

    run_at = gate.GitHub.run_at

    def latest_run(self, workflow):
        return next((r for r in self.runs_for("c" * 40) if r["id"] == workflow), None)

    def artifacts(self, run):
        return []

    def jobs(self, run):
        names = {"ci": ["checks", "security", "operational-security"], "images": ["build (amd64)", "build (arm64)"]}[run["id"]]
        return [{"name": n, "conclusion": "failure" if n in self.red else "success"} for n in names]


class OperationTest(unittest.TestCase):
    """The green of `security` authorizes nothing."""

    def test_only_the_full_gate_on_the_exact_commit_counts(self):
        self.assertTrue(gate.operational(GitHub(), "c" * 40)[0])
        for name, gh in {"the known finding": GitHub(red=["operational-security"]), "one architecture": GitHub(red=["build (arm64)"]),
                         "a pull request's run": GitHub(event="pull_request"), "an earlier commit": GitHub(sha="d" * 40)}.items():
            with self.subTest(name):
                self.assertFalse(gate.operational(gh, "c" * 40)[0])

    def test_a_candidate_a_publication_and_a_release_are_refused_with_the_known_finding(self):
        """`security` is green in both; the gates read `operational-security`."""
        gates = json.loads((ROOT / "release-gates.json").read_text())
        gh, commit, tags = GitHub(red=["operational-security"]), "c" * 40, {"v0.7.0"}
        for out in (candidate.check("v0.8.0-rc.8", commit, "C1-smoke", gh, gates, tags=tags, tag_of=lambda t: None),
                    candidate.check("v0.8.0-rc.8", commit, None, gh, gates, tags=tags, tag_of=lambda t: None),
                    gate.check("v0.8.0", commit, gh, gates, tags=tags), gate.check("v0.8.0", commit, gh, gates, tags=tags, publish=True)):
            said = {r["condition"]: r for r in out["results"]}
            self.assertFalse(said["operational security"]["ok"])
            self.assertIn("operational-security: failure", said["operational security"]["detail"])
            self.assertFalse(out["ok"])

    def test_nothing_operational_reads_the_differential_result(self):
        for d in ("tools/release", "tools/lifecycle", "infra/github", "adapters"):
            for f in (ROOT / d).rglob("*"):
                if f.suffix in (".py", ".yml", ".json") and f.is_file():
                    text = f.read_text()
                    self.assertNotIn("pdr-integration", text, f)
                    self.assertNotIn("integration.py", text, f)
                    self.assertNotIn("development_merge", text, f)


class WorkflowTest(unittest.TestCase):
    ci = (ROOT / ".github/workflows/ci.yml").read_text()

    def job(self, name):
        return re.split(r"\n  [a-z-]+:\n    name:", self.ci[self.ci.index(f"\n  {name}:\n") + 3:])[0]

    def test_the_judge_is_mains(self):
        j = self.job("security")
        for part in ("'HEAD^1'", '"$JUDGE/tools/security/integration.py"', '"$JUDGE/tools/security/sources.py"', '"$judge/tools/security/install.sh"',
                     "set -euo pipefail", "github.event.pull_request.head.sha"):
            self.assertIn(part, j)

    def test_nothing_of_the_pull_request_runs(self):
        """It is data. One of its scripts, run before the comparison, could replace the scanner or the judge."""
        j = self.job("security")
        runs = [x.strip() for x in j.splitlines() if re.search(r"\.(sh|py)\b", x) and not x.lstrip().startswith(("#", "- "))]
        self.assertEqual(len(runs), 7, runs)
        for x in runs:
            self.assertRegex(x, r'^("?\$trusted/|cp "\$trusted/|GIT_ALLOW_PROTOCOL=https "\$RUNNER_TEMP/pin/|if \[\[ -f "\$trusted/|"\$judge/|python "\$JUDGE/)')
        self.assertNotIn("pull_request_target", self.ci)
        self.assertNotIn("secrets.", j)
        self.assertEqual(re.findall(r"^      ([a-z-]+: \w+)", j[j.index("permissions:"):j.index("steps:")], re.MULTILINE), ["contents: read", "pull-requests: read"])

    def test_no_trusted_script_imports_from_the_pull_request(self):
        """`python3 -m` and `-c` import from the current folder, here the pull request: a planted venv/__main__.py ran
        inside main's own install.sh, before the comparison (reproduced on 2026-12-30)."""
        found = 0
        for name in ("tools/security/install.sh", "tools/upstream/fetch.sh"):
            text = (ROOT / name).read_text()
            for call in re.findall(r"^[^#\n]*?\bpython3? +(-.*)$", text, re.MULTILINE):
                found += 1
                self.assertRegex(call, r"^-I ", name)
        self.assertEqual(found, 2)
        self.assertIn('\ncd "$ROOT"', (ROOT / "tools/security/install.sh").read_text())
        self.assertNotRegex(self.job("security"), r"python3? +-")

    def test_no_way_around_a_failure(self):
        for name in ("ci", "images", "k6", "release", "campaign"):
            self.assertNotIn("continue-on-error", (ROOT / f".github/workflows/{name}.yml").read_text(), name)
        for name in ("security", "operational-security"):
            self.assertNotIn("|| true", self.job(name))

    def test_the_full_gate_is_not_the_differential_one(self):
        j = self.job("operational-security")
        self.assertIn("scan.py deps --kev", j)
        self.assertNotIn("integration.py", j)
        self.assertIn("if: github.event_name != 'pull_request'", j)

    def test_no_active_workflow_can_publish(self):
        """Publication exists only as an inactive template: no workflow pushes an image, signs, tags or releases."""
        words = re.compile(r"docker push|put-image|packages: write|attestations: write|contents: write|gh release (create|upload|edit)|git push|git tag -|"
                           r"imagetools create|docker/build-push-action|softprops|skopeo copy|crane (push|copy)|oras push|PDR_PUBLISH_ROLE|aws-publish|--push\b")
        for f in (ROOT / ".github/workflows").glob("*.yml"):
            used = [x for x in f.read_text().splitlines() if words.search(x.split(" #")[0]) and not x.lstrip().startswith("#")]
            self.assertEqual(used, [], f.name)
        self.assertFalse((ROOT / ".github/workflows/publish.yml").exists())

    def test_every_dependency_file_is_found(self):
        if not (ROOT / ".upstream").exists():
            self.skipTest("needs the pinned upstream (tools/upstream/fetch.sh)")
        names = {f.relative_to(ROOT).as_posix() for f in scan.dependency_files(ROOT)}
        self.assertLessEqual({"images/pipeline/constraints.txt", "images/pipeline/requirements.txt", "tools/requirements-aws.txt",
                              "tools/requirements-dev.txt", ".upstream/requirements.txt"}, names)


if __name__ == "__main__":
    unittest.main()
