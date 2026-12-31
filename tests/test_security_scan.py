"""The security gate (D-37, D-124, D-125, 0.8-109): each planted defect fails it, and nothing unknown passes for clean."""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import sqlite3
import sys
import tarfile
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.security import exceptions as X
from tools.security import observe, scan
from tools.security import sources as S

NOW = dt.datetime(2026, 12, 30, 12, 0, tzinfo=dt.UTC)
KEV = S.Kev({"CVE-2026-1111"}, {})
OP = {"schema": "pdr-operational/1", "architectures": ["amd64"], "images": ["pipeline", "api"], "disabled": []}
WAIVER = {"scope": "image:dashboard", "architecture": "any", "package": "pillow", "version": "11.3.0", "ids": ["CVE-2026-1"],
          "severity": "Critical", "classification": "accepted-risk", "context": "ci-only", "evidence": ["x"], "reason": "r",
          "owner": "o", "decision": "D-1", "approved_by": "a", "approved_on": "2026-12-01", "expires": "2027-01-01"}
EVIDENCED = WAIVER | {"scope": "image:pipeline", "context": "operational", "classification": "version-not-affected"}


def match(pkg="pillow", ver="11.3.0", i="CVE-2026-1", sev="Critical", related=(), kev=()):
    return {"vulnerability": {"id": i, "severity": sev, "fix": {"versions": ["9"], "state": "fixed"}, "knownExploited": [{"cve": k} for k in kev]},
            "relatedVulnerabilities": [{"id": r} for r in related], "artifact": {"name": pkg, "version": ver, "type": "python"}}


def report(*matches, built="2026-12-30T06:00:00Z", **status):
    return {"matches": list(matches), "descriptor": {"name": "grype", "version": "1", "db": {"status": {
        "schemaVersion": "v6", "built": built, "valid": True, "path": "/x",
        "from": "https://db.example.invalid/db.tar.zst?checksum=sha256%3A" + "a" * 64} | status}}}


def judge(*matches, waivers=(WAIVER,), scope="image:dashboard", now=NOW, arch="amd64", failures=()):
    return scan.judge(scan.grype_findings(report(*matches)), scope, scan.image_blocking, list(waivers), now, KEV, arch, OP, failures)


class FindingsTest(unittest.TestCase):
    def test_critical_blocks_unless_an_exception_covers_it(self):
        self.assertTrue(judge(match())["ok"])
        for name, m in {"another identifier": match(i="CVE-2026-2"), "another version": match(ver="12.0.0")}.items():
            with self.subTest(name):
                self.assertFalse(judge(m)["ok"])
        self.assertTrue(judge(match("x", "1", "CVE-2026-3", "High"))["ok"])  # counted and reviewed, not blocking (D-37)

    def test_unknown_severity_blocks(self):
        for sev in ("Unknown", "", None, "something new"):
            with self.subTest(sev):
                self.assertFalse(judge(match("x", "1", "CVE-2026-3", sev))["ok"])

    def test_known_exploited_blocks_whatever_its_severity_and_name(self):
        for name, m in {"low": match("x", "1", "CVE-2026-1111", "Low"),
                        "by a related identifier": match("x", "1", "GHSA-aaaa-bbbb-cccc", "Medium", related=["CVE-2026-1111"]),
                        "by the scanner's own data": match("x", "1", "CVE-2026-9", "Low", kev=["CVE-2026-9"])}.items():
            with self.subTest(name):
                r = judge(m)
                self.assertFalse(r["ok"])
                self.assertTrue(r["blocking"][0]["exploited"])

    def test_the_digits_of_another_series_are_not_a_cve(self):
        self.assertEqual(KEV.hits(["GO-2026-1111"]), [])
        self.assertEqual(KEV.hits(["BIT-dotnet-sdk-2026-1111"]), ["CVE-2026-1111"])

    def test_a_failure_of_the_scan_is_not_zero_findings(self):
        self.assertFalse(judge(failures=["the SBOM names nothing"], waivers=())["ok"])

    def test_deps_threshold_and_unknown_score(self):
        def j(score):
            raw = {"results": [{"source": {"path": "requirements.txt"}, "packages": [{"package": {"name": "a", "version": "1"}, "groups": [
                {"ids": ["PYSEC-1"], "aliases": [], "max_severity": score}]}]}]}
            return scan.judge(scan.osv_findings(raw), "deps", scan.deps_blocking, [], NOW, KEV, op=OP)["ok"]
        self.assertEqual([j("6.9"), j("7.0"), j("")], [True, False, False])

    def test_deps_every_pin_must_have_been_identified(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "requirements.txt"
            f.write_text("# c\nPy_Arrow==1.0  # x\npsycopg[binary]==3.3.6\n")
            pkgs = [{"package": {"name": n, "version": v}} for n, v in (("py-arrow", "1.0"), ("psycopg", "3.3.6"))]
            raw = lambda ps: {"results": [{"source": {"path": str(f)}, "packages": ps}]}
            self.assertEqual(scan.osv_unread(raw(pkgs), [f]), [])
            self.assertTrue(scan.osv_unread(raw(pkgs[:1]), [f]))
            self.assertTrue(scan.osv_unread({"results": []}, [f]))
            f.write_text("nothing\n")
            self.assertTrue(scan.osv_unread(raw(pkgs), [f]))


class ExceptionsTest(unittest.TestCase):
    def test_valid_ones(self):
        self.assertEqual(X.problems(WAIVER, NOW.date(), OP), [])
        self.assertEqual(X.problems(EVIDENCED, NOW.date(), OP), [])

    def test_what_makes_one_not_count(self):
        cases = {f"no {k}": {k: None} for k in WAIVER} | {
            "expired": {"expires": "2026-12-29"}, "over 90 days": {"expires": "2027-03-02"}, "from the future": {"approved_on": "2026-12-31"},
            "generic version": {"version": "*"}, "generic identifier": {"ids": ["*"]}, "no identifier": {"ids": []},
            "generic scope": {"scope": "image:*"}, "revoked": {"revoked": "2026-12-20"}, "unknown class": {"classification": "fine"},
            "wrong context": {"context": "operational"}}
        for name, change in cases.items():
            with self.subTest(name):
                self.assertTrue(X.problems(WAIVER | change, NOW.date(), OP))
                self.assertFalse(judge(match(), waivers=[WAIVER | change])["ok"])

    def test_risk_releases_nothing_used_in_operation(self):
        for scope in ("image:pipeline", "image:api", "image:something-new", "deps"):
            for classification in ("accepted-risk", "reduced-exposure"):
                with self.subTest(scope=scope, classification=classification):
                    w = EVIDENCED | {"scope": scope, "classification": classification}
                    self.assertTrue(X.problems(w, NOW.date(), OP))
        self.assertTrue(judge(match(), waivers=[EVIDENCED], scope="image:pipeline")["ok"])

    def test_entering_kev_ends_it_without_anybody(self):
        m = match(related=["CVE-2026-1111"])
        self.assertFalse(judge(m)["ok"])
        self.assertIn("revoked", judge(m)["blocking"][0]["why"])
        w = EVIDENCED | {"classification": "vulnerability-not-applicable"}
        self.assertFalse(judge(m, waivers=[w], scope="image:pipeline")["ok"])
        self.assertTrue(judge(m, waivers=[EVIDENCED], scope="image:pipeline")["ok"])  # by evidence that it is not affected

    def test_one_that_nothing_uses_is_reported(self):
        r = judge(match("x", "1", "CVE-2026-3", "Low"))
        self.assertEqual((r["ok"], r["unused_waivers_in_scope"][0]["package"]), (True, "pillow"))

    def test_a_worse_severity_or_another_architecture(self):
        self.assertFalse(judge(match(sev="Critical"), waivers=[WAIVER | {"severity": "High"}])["ok"])
        self.assertFalse(judge(match(), waivers=[WAIVER | {"architecture": "arm64"}])["ok"])

    def test_an_artifact_exception_is_for_one_file(self):
        w = EVIDENCED | {"scope": "artifact:jar", "sha256": "a" * 64}
        f = scan.grype_findings(report(match()))[0]
        self.assertTrue(X.matching(w, "artifact:jar", "amd64", f | {"files": ["a" * 64]}))
        self.assertFalse(X.matching(w, "artifact:jar", "amd64", f | {"files": ["b" * 64]}))
        self.assertTrue(X.problems(w | {"sha256": None}, NOW.date(), OP))

    def test_repository_exceptions_are_complete(self):
        """Expiry is judged when a scan runs; the rest never depends on the day."""
        op = X.operational()
        for w in X.load():
            with self.subTest(w["package"]):
                self.assertEqual(X.problems(w, dt.date.fromisoformat(w["approved_on"]), op), [])
                self.assertEqual(w["context"], "ci-only")


class SourcesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kev = Path(tmp.name) / "kev.json"

    def fetch(self, ids=("CVE-2026-1111",), now=NOW, **change):
        doc = {"catalogVersion": "2026.12.30", "count": len(ids), "vulnerabilities": [{"cveID": i} for i in ids]} | change
        return S.fetch_kev(self.kev, lambda: json.dumps(doc).encode(), now)

    def test_kev_says_its_source_time_and_hash(self):
        rec = self.fetch()
        self.assertEqual((rec["catalog_version"], rec["retrieved_at"]), ("2026.12.30", "2026-12-30T12:00:00Z"))
        self.assertEqual(rec["sha256"], hashlib.sha256(self.kev.read_bytes()).hexdigest())

    def test_kev_defects(self):
        for name, change in {"empty": {"ids": ()}, "incomplete": {"count": 2}, "not a catalog": {"vulnerabilities": "x"}}.items():
            with self.subTest(name), self.assertRaises(S.Untrusted):
                self.fetch(**change)
        self.fetch()
        with self.assertRaises(S.Untrusted):
            S.load_kev(self.kev, NOW + dt.timedelta(hours=25))
        self.kev.write_text(self.kev.read_text().replace("1111", "2222"))
        with self.assertRaises(S.Untrusted):
            S.load_kev(self.kev, NOW)
        with self.assertRaises(S.Untrusted):
            S.load_kev(self.kev.with_name("absent"), NOW)

    def test_the_database_is_identified_fresh_and_valid(self):
        self.assertEqual(S.database(report(), NOW)["checksum"], "sha256:" + "a" * 64)
        for name, r in {"old": report(built="2026-12-29T06:00:00Z"), "no build time": report(built=None), "no source": report(**{"from": ""}),
                        "not valid": report(valid=False), "in error": report(error="x"), "future": report(built="2026-12-31T06:00:00Z"),
                        "no descriptor": {"matches": []}}.items():
            with self.subTest(name), self.assertRaises(S.Untrusted):
                S.database(r, NOW)

    def test_a_configuration_in_the_folder_is_not_read(self):
        """The real Grype reads .grype.yaml of its folder: with an `ignore` rule it answered nothing (measured 2026-12-30)."""
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp)
            (top / ".grype.yaml").write_text("ignore: []\n")
            (top / "grype").write_text('#!/bin/sh\n[ -z "$(ls -A . | grep -v none)" ] && [ "$1" = -c ] && [ ! -s "$2" ] && [ "${2%.yaml}" != "$2" ] && echo "{\\"ok\\": 1}" || echo "{}"\n')
            (top / "grype").chmod(0o755)
            before = os.getcwd()
            self.addCleanup(os.chdir, before)
            os.chdir(top)
            with mock.patch.dict(os.environ, {"PATH": f"{top}:{os.environ['PATH']}"}):
                self.assertEqual(scan.grype(Path("x.json")), {"ok": 1})
            os.chdir(before)

    def test_the_paths_come_after_the_options(self):
        """As the workflows write them. Python 3.12, the version of the runners, refused it with parse_args."""
        for tool in ("scan", "integration"):
            text = (Path(scan.__file__).parent / f"{tool}.py").read_text()
            self.assertIn("ap.parse_intermixed_args(argv)", text)
            self.assertNotIn("ap.parse_args(", text)

    def test_a_missed_canary_fails(self):
        names = [c["name"] for c in json.loads(S.CANARIES.read_text())["components"]]
        self.assertEqual(S.check_canaries(report(*(match(n) for n in names))), len(names))
        for missed in names:
            with self.subTest(missed), self.assertRaises(S.Untrusted):
                S.check_canaries(report(*(match(n) for n in names if n != missed)))


def native(text: bytes) -> bytes:
    return b"\x7fELF" + b"\0" * 60 + text


class ArtifactTest(unittest.TestCase):
    """Whole runs of the gate, with the scanner replaced and everything else real."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.db = self.dir / "db"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE cpes (id, vendor, product)")
            db.execute("CREATE TABLE affected_cpe_handles (cpe_id)")
            db.execute("INSERT INTO cpes VALUES (1, 'zlib', 'zlib'), (2, 'google', 'brotli')")
            db.execute("INSERT INTO affected_cpe_handles VALUES (1), (2)")
        self.register = self.dir / "embedded.json"
        self.register.write_text("{}")
        self.canaries = [match(c["name"]) for c in json.loads(S.CANARIES.read_text())["components"]]
        self.finds: list[dict] = []
        self.database = {}
        doc = {"catalogVersion": "1", "count": 1, "vulnerabilities": [{"cveID": "CVE-2026-1111"}]}
        S.fetch_kev(self.dir / "kev.json", lambda: json.dumps(doc).encode())

    def fake_grype(self, sbom: Path) -> dict:
        built = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.stamp = getattr(self, "stamp", built)
        canary = sbom == S.CANARIES
        extra = {} if canary else self.database
        return report(*(self.canaries if canary else self.finds), built=self.stamp, **({"path": str(self.db)} | extra))

    def gate(self, path: Path) -> dict:
        with mock.patch.object(scan, "grype", self.fake_grype), mock.patch.object(scan, "EMBEDDED", self.register), \
                mock.patch("sys.stdout", io.StringIO()):
            code = scan.main(["artifact", str(path), "--name", "t", "--kev", str(self.dir / "kev.json"), "--out", str(self.dir / "out"), "--arch", "amd64"])
        doc = json.loads((self.dir / "out/scan-artifact-t.json").read_text())
        self.assertEqual(code == 0, doc["ok"])
        return doc

    def zipped(self, **files) -> Path:
        p = self.dir / "a.zip"
        with zipfile.ZipFile(p, "w") as z:
            for name, data in files.items():
                z.writestr(name.replace("__", "/"), data)
        return p

    LIB = native(b"\0inflate 1.3.1 Copyright 1995-2024 Mark Adler\0")

    def test_a_known_library_passes(self):
        doc = self.gate(self.zipped(**{"lib.so": self.LIB}))
        self.assertTrue(doc["ok"], doc)
        self.assertEqual(doc["asked_with"]["canaries_found"], len(self.canaries))
        sbom = json.loads((self.dir / "out/embedded-t.cdx.json").read_text())
        self.assertEqual([c["cpe"] for c in sbom["components"]], ["cpe:2.3:a:zlib:zlib:1.3.1:*:*:*:*:*:*:*"])

    def test_a_compiled_in_library_without_a_version_blocks_until_it_is_registered(self):
        data = native(b"\0BrotliDecoderDecompress\0")
        path = self.zipped(**{"lib.so": data})
        self.assertIn("brotli: compiled in, version not known", self.gate(path)["parts"]["t"]["failures"][0])
        entry = {"name": "brotli", "version": "1.1.0", "file_sha256": hashlib.sha256(data).hexdigest(), "identified_by": "file-hash", "confidence": "high", "evidence": ["x"]}
        self.register.write_text(json.dumps({"components": [entry]}))
        self.assertTrue(self.gate(path)["ok"])
        self.finds = [match("brotli", "1.1.0", "CVE-2026-1111", "High")]
        doc = self.gate(path)
        self.assertEqual(doc["parts"]["t"]["blocking"][0]["exploited"], ["CVE-2026-1111"])
        self.finds = []
        for change in ({"evidence": []}, {"file_sha256": "0" * 64}, {"version": None}):
            self.register.write_text(json.dumps({"components": [entry | change]}))
            self.assertFalse(self.gate(path)["ok"], change)

    def test_a_library_the_database_does_not_know_blocks(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM affected_cpe_handles WHERE cpe_id = 1")
        self.assertIn("has nothing about it", self.gate(self.zipped(**{"lib.so": self.LIB}))["parts"]["t"]["failures"][0])

    def test_machine_code_nobody_explained_blocks(self):
        silent = native(b"nothing here")
        path = self.zipped(**{"lib.so": self.LIB, "other.so": silent})
        self.assertIn("not explained", self.gate(path)["parts"]["t"]["failures"][0])
        self.register.write_text(json.dumps({"explained": [{"file_sha256": hashlib.sha256(silent).hexdigest(), "by": "x", "evidence": ["y"]}]}))
        self.assertTrue(self.gate(path)["ok"])

    def test_nothing_identified_is_not_clean(self):
        self.assertFalse(self.gate(self.zipped(**{"readme.txt": b"x"}))["ok"])

    def test_a_library_inside_a_jar_inside_a_jar(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            z.writestr("META-INF/maven/g/old/pom.properties", "groupId=g\nartifactId=old\nversion=1.9\n")
        self.finds = [match("old", "1.9", "CVE-2026-5")]
        doc = self.gate(self.zipped(**{"lib__inner.jar": inner.getvalue()}))
        self.assertEqual(doc["parts"]["t"]["blocking"][0]["package"], "old")
        self.assertIn('"purl": "pkg:maven/g/old@1.9"', (self.dir / "out/embedded-t.cdx.json").read_text())

    def test_a_database_that_changes_between_the_canaries_and_the_scan(self):
        self.database = {"from": "https://db.example.invalid/x?checksum=sha256%3A" + "b" * 64}
        self.assertIn("changed", self.gate(self.zipped(**{"lib.so": self.LIB}))["error"])

    def test_a_broken_scanner_or_artifact_fails(self):
        self.canaries.pop()
        self.assertIn("canaries", self.gate(self.zipped(**{"lib.so": self.LIB}))["error"])
        broken = self.dir / "b"
        broken.mkdir()
        (broken / "x.jar").write_bytes(b"not a zip")
        self.assertIsNotNone(self.gate(broken)["error"])

    def test_a_file_put_in_the_place_of_a_debian_one_is_read(self):
        def image(data: bytes) -> dict:
            p = self.dir / "i.tar"
            md5 = hashlib.md5(self.LIB, usedforsecurity=False).hexdigest()
            with tarfile.open(p, "w") as t:
                for name, content in (("var/lib/dpkg/info/z.md5sums", f"{md5}  usr/lib/z.so\n".encode()), ("usr/lib/z.so", data)):
                    info = tarfile.TarInfo(name)
                    info.size = len(content)
                    t.addfile(info, io.BytesIO(content))
            return observe.observe(p)
        self.assertEqual((image(self.LIB)["debian_files"], image(self.LIB)["files"]), (1, []))
        other = image(native(b"\0inflate 1.2.11 Copyright 1995-2017 Mark Adler\0"))
        self.assertEqual([(n["name"], n["version"]) for n in other["names"]], [("zlib", "1.2.11")])

    def test_openssl_keeps_its_letter(self):
        doc = observe.observe(self.zipped(**{"x.so": native(b"\0OpenSSL 1.1.1k  FIPS 25 Mar 2021\0OpenSSL 3.6.2 7 Apr 2026\0")}))
        self.assertEqual([n["version"] for n in doc["names"]], ["1.1.1k", "3.6.2"])

    def test_the_reader_knows_the_layout_of_python_packages(self):
        doc = observe.observe(self.zipped(**{"sp__pkg.so": self.LIB, "sp__The_Pkg-1.0.dist-info__RECORD": "pkg.so,sha256=x,1\n"}))
        self.assertEqual(doc["names"][0]["owner"], "the-pkg==1.0")


class RepositoryTest(unittest.TestCase):
    def test_every_scan_in_a_workflow_has_a_kev_snapshot(self):
        calls = 0
        for wf in [*(ROOT / ".github/workflows").glob("*.yml"), *(ROOT / "infra/github/templates").glob("*.yml")]:
            text = wf.read_text().replace("\\\n", " ")
            for line in text.splitlines():
                if "security/scan.py" in line and "run:" not in line and not line.lstrip().startswith("#"):
                    calls += 1
                    self.assertIn("--kev", line, wf.name)
                    self.assertLess(text.index("sources.py kev"), text.index(line), wf.name)
        self.assertGreaterEqual(calls, 6)

    def test_what_is_disabled_is_named_and_decided(self):
        op = X.operational()
        self.assertEqual(op["architectures"], ["amd64"])
        for d in op["disabled"]:
            self.assertTrue(d["artifact"] and d["decision"] and d["why"], d)
        lock = json.loads((ROOT / "tools/inputs/campaign-inputs.lock.json").read_text())["files"]
        jar = next(f["sha256"] for f in lock.values() if f["kind"] == "synthea")
        self.assertIn(jar, [d.get("sha256") for d in op["disabled"]])

    def test_main_keeps_the_result_of_each_commit(self):
        for name in ("ci.yml", "images.yml"):
            self.assertIn("cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}", (ROOT / ".github/workflows" / name).read_text())


if __name__ == "__main__":
    unittest.main()
