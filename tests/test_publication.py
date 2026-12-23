"""The publication barrier (D-117) fails closed: with made-up identifiers and credentials, in every form a
published file may hold them, nothing reaches the published directory unsanitized; and a refusal never takes
away what a destroy, a cleanup or an audit needs."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import ClassVar
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.security import publication as P
from tools.security import sanitize

ACCOUNT = "9876" + "54321098"
ARN = "arn:aws:iam:" + f":{ACCOUNT}:role/pdr/made-up"
ACCESS = "ASIA" + "QWERTYUIOPASDFGH"
SECRET = "m4deUpS3cret/" + "K7MDENGbPxRfiCYzEXAMPLE+abc"
SESSION = "IQoJb3JpZ2lu" + "X2VjEMade0Up1Token2" * 4
UNIQUE = "AROA" + "QWERTYUIOPASDFGHJ"
ENDPOINT = "pdr-made-up.c1a2b3c4d5e6.us-east-1.rds" + ".amazonaws.com"
VALUES = (ACCOUNT, ACCESS, SECRET, SESSION, UNIQUE, ENDPOINT)
ENV = {"AWS_ACCESS_KEY_ID": ACCESS, "AWS_SECRET_ACCESS_KEY": SECRET, "AWS_SESSION_TOKEN": SESSION, "PDR_ROLE_ARN": ARN}
KNOWN = P.live_values(ENV)
PLAIN = f"role {ARN}\nkey {ACCESS}\naws_secret_access" + f"_key = {SECRET}\ntoken {SESSION}\nid {UNIQUE}\nhost {ENDPOINT}\n"
FIELDS = {"arn": ARN, "SecretAccessKey": SECRET, "SessionToken": SESSION, "AccessKeyId": ACCESS, "id": UNIQUE,
          "Endpoint": {"Address": ENDPOINT, "Port": 5432}, "account": int(ACCOUNT)}


def b64(value: str, shift: int = 0) -> str:
    return base64.b64encode(b"x" * shift + value.encode()).decode()


class BarrierCase(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)
        self.src, self.dest = self.tmp / "src", self.tmp / "out"
        self.src.mkdir()
        (self.tmp / "runner").mkdir()
        env = mock.patch.dict("os.environ", {"RUNNER_TEMP": str(self.tmp / "runner")})
        env.start()
        self.addCleanup(env.stop)

    def put(self, name: str, data: str | bytes, where: Path | None = None) -> Path:
        p = (where or self.src) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        return p

    def published(self, where: Path | None = None) -> dict[str, bytes]:
        where = where or self.dest
        return {p.relative_to(where).as_posix(): p.read_bytes() for p in where.rglob("*") if p.is_file()}

    def assertNoValue(self, files: dict[str, bytes]):
        for name, data in files.items():
            for v in VALUES:
                self.assertFalse(v in name or any(f in data for f in P.encodings(v)), f"a value is in {name}")

    def assertWithheld(self, known=KNOWN) -> str:
        with self.assertRaises(P.Withheld) as c:
            P.publish(self.src, self.dest, known)
        files = self.published()
        self.assertEqual({n for n in files if Path(n).name not in P.JOB_RECORDS}, {P.NOTICE})
        self.assertNoValue({**files, "message": str(c.exception).encode()})
        self.assertEqual(list((self.tmp / "runner").iterdir()), [], "no copy is left behind")
        return str(c.exception)


class FormatsTest(BarrierCase):
    """What can be sanitized is published, sanitized and still readable."""

    def test_every_published_format(self):
        row = io.StringIO()
        csv.writer(row).writerows([["name", "value", "n"], ["arn, quoted", ARN, 1], ['a "b"', PLAIN, 2]])
        self.put("deploy/apply.log", PLAIN)
        self.put("deploy/plan.log", f"\x1b[1m+ role = \"{ARN}\"\x1b[0m\r\n" + PLAIN)
        self.put("deploy/deploy.json", json.dumps(FIELDS))
        self.put("steps/a.jsonl", json.dumps(FIELDS) + "\n" + json.dumps({"ok": 1}) + "\n")
        self.put("table.csv", row.getvalue())
        self.put("REPORT.md", f"| ARN | `{ARN}` |\n|---|---|\n{PLAIN}")
        self.put("figure.svg", f'<svg xmlns="http://www.w3.org/2000/svg"><text id="a">{ARN}</text></svg>')
        self.put("report.html", f"<html><body><p>{PLAIN}</p></body></html>")
        self.put("no-extension", PLAIN)
        P.publish(self.src, self.dest, KNOWN)
        files = self.published()
        self.assertEqual(set(files), {p.relative_to(self.src).as_posix() for p in self.src.rglob("*") if p.is_file()})
        self.assertNoValue(files)
        self.assertEqual(json.loads(files["deploy/deploy.json"])["Endpoint"]["Port"], 5432)
        self.assertEqual([len(r) for r in csv.reader(io.StringIO(files["table.csv"].decode()))], [3, 3, 3])
        self.assertEqual([len(json.loads(x)) for x in files["steps/a.jsonl"].splitlines()], [7, 1])
        self.assertIn("arn", "".join(ET.fromstring(files["figure.svg"]).itertext()))

    def test_escaped_forms(self):
        text = PLAIN
        for depth in range(4):
            self.put(f"nested-{depth}.json", json.dumps({"log": text, "again": [json.dumps(FIELDS)]}))
            self.put(f"nested-{depth}.log", "prefix " + json.dumps({"log": text}))
            text = json.dumps({"inner": text})
        self.put("unicode.json", '{"a": "' + "".join(f"\\u{ord(c):04x}" for c in ARN) + '"}')
        self.put("slash.json", json.dumps(FIELDS).replace("/", "\\/"))
        P.publish(self.src, self.dest, KNOWN)
        files = self.published()
        self.assertNoValue(files)
        for name in (n for n in files if n.endswith(".json")):
            self.assertNoValue({name: repr(json.loads(files[name])).encode()})

    def test_bare_values_without_a_name_that_gives_them_away(self):
        self.put("a.log", f"{SECRET}\n{SESSION}\nx{ACCOUNT}x\n")
        P.publish(self.src, self.dest, KNOWN)
        self.assertNoValue(self.published())

    def test_an_arn_without_a_resource(self):
        self.put("a.json", json.dumps({"reason": "not authorized on resource: arn:aws:sqs:" + f"us-east-1:{ACCOUNT}: because"}))
        P.publish(self.src, self.dest, {})
        self.assertNoValue(self.published())

    def test_a_clean_file_is_published_byte_for_byte(self):
        data = {"a.json": b'{"b":  1.50,\r\n "c": [1e3]}\r\n', "b.csv": b"a;b\r\n1;2\r\n", "c.log": "não\n".encode()}
        for n, d in data.items():
            self.put(n, d)
        self.assertEqual(P.publish(self.src, self.dest, KNOWN)["replacements"], {})
        self.assertEqual(self.published(), data)

    def test_what_was_already_in_the_published_directory_is_checked_too(self):
        self.put("earlier.log", PLAIN, self.dest)
        self.put("a.log", "ok\n")
        P.publish(self.src, self.dest, KNOWN)
        self.assertEqual(set(self.published()), {"earlier.log", "a.log"})
        self.assertNoValue(self.published())


class RefusalTest(BarrierCase):
    """What cannot be sanitized or checked is not published, and neither is anything beside it."""

    def refused(self, name: str, data: str | bytes, known=KNOWN) -> str:
        self.put("beside.log", "harmless\n")
        p = self.put(name, data)
        why = self.assertWithheld(known)
        p.unlink()
        shutil.rmtree(self.dest)
        return why

    def test_binary_and_compressed(self):
        import gzip
        for name, data in (("a.bin", b"\xff\xfe\x00"), ("nul.log", b"a\0b"), ("a.gz", gzip.compress(PLAIN.encode())),
                           ("utf16.txt", PLAIN.encode("utf-16"))):
            with self.subTest(name):
                self.assertIn("not a text file", self.refused(name, data))

    def test_links(self):
        self.put("beside.log", "harmless\n")
        outside = self.put("outside.log", PLAIN, self.tmp)
        (self.src / "link.log").symlink_to(outside)
        self.assertIn("not a text file", self.assertWithheld())

    def test_encoded_credentials(self):
        forms = [("hex", SECRET.encode().hex()), ("HEX", ACCOUNT.encode().hex().upper())]
        forms += [(f"base64 {kind} {i}", b64(v, i)) for kind, v in (("secret", SECRET), ("account", ARN)) for i in range(3)]
        for name, value in forms:
            with self.subTest(name):
                self.assertIn("a known", self.refused("a.json", json.dumps({"payload": value})))

    def test_file_name(self):
        self.assertIn("file name", self.refused(f"logs/{ACCOUNT}.log", "ok\n"))

    def test_sanitizer_that_misses_breaks_or_fails(self):
        real = sanitize.Sanitizer.text
        cases = {"misses": lambda s, t, markup=False: t, "breaks the JSON": lambda s, t, markup=False: real(s, t, markup) + "}",
                 "fails": mock.Mock(side_effect=MemoryError)}
        for name, broken in cases.items():
            with self.subTest(name), mock.patch.object(P.Sanitizer, "text", broken):
                self.refused("a.json", json.dumps(FIELDS))

    def test_check_that_fails(self):
        with mock.patch.object(P, "problems_of", side_effect=RuntimeError(ARN)):
            self.put("a.log", "ok\n")
            with self.assertRaises(P.Withheld) as c:
                P.clean_copy([self.src], KNOWN)
        self.assertNotIn(ACCOUNT, str(c.exception))

    def test_sealed_package_is_published_as_sealed_or_not_at_all(self):
        import hashlib
        for text, ok in (("clean\n", True), (PLAIN, False)):
            self.put("evidence/a.log", text)
            self.put("evidence/SHA256SUMS", f"{hashlib.sha256(text.encode()).hexdigest()}  a.log\n")
            if ok:
                P.publish(self.src, self.dest, KNOWN)
                self.assertEqual(self.published()["evidence/a.log"], text.encode())
            else:
                self.assertIn("SHA256SUMS", self.assertWithheld())

    def test_the_published_directory_is_untouched_while_the_copy_is_checked(self):
        """A process killed at any point before the end leaves nothing unchecked."""
        self.put("a.log", PLAIN)
        seen = []
        real = P.problems_of

        def look(*a):
            seen.append(self.dest.exists())
            return real(*a)
        with mock.patch.object(P, "problems_of", look):
            P.publish(self.src, self.dest, KNOWN)
        self.assertTrue(seen and not any(seen))


class CleanupTest(BarrierCase):
    """A refusal never takes away what a destroy, a cleanup or an audit needs."""

    DEP = "smoke-01010000-ab12"
    RECORDS: ClassVar[dict] = {
        "deploy/deployment.json": {"deployment_id": DEP, "apply_started": True, "lease_valid_until": "2026-01-01T10:00:00+00:00"},
        "plan/handoff.json": {"deployment_id": DEP, "generated_at": "2026-01-01T10:00:00.123456+00:00", "eligible_count": 1,
                              "hashes": ["0123456789ab" * 5 + "0123"], "check": "9" * 64},
        "execute/ownership.json": {"deployment_id": DEP, "owner_id": "1" * 20 + "a" + "2" * 11, "generation": 3}}

    def test_kept_unchanged_when_the_rest_is_withheld_or_published(self):
        texts = {n: json.dumps(d, indent=2) + "\n" for n, d in self.RECORDS.items()}
        for n, t in texts.items():
            self.put(n, t)
        P.publish(self.src, self.dest, KNOWN)
        self.assertEqual({n: d.decode() for n, d in self.published().items()}, texts)
        self.put("bad.bin", b"\xff\x00")
        self.assertWithheld()
        self.assertEqual({n: d.decode() for n, d in self.published().items() if n != P.NOTICE}, texts)

    def test_nothing_else_passes_as_one(self):
        good = self.RECORDS["deploy/deployment.json"]
        cases = [{**good, "note": "x"}, {**good, "deployment_id": ARN}, {**good, "lease_valid_until": SECRET}, {}, [good],
                 {**good, "apply_started": 1}, {**good, "deployment_id": f"smoke-{ACCOUNT}"}]
        for doc in cases:
            self.assertFalse(P.is_job_record("deployment.json", json.dumps(doc), KNOWN), sorted(doc))
        self.assertTrue(P.is_job_record("deployment.json", json.dumps(good), KNOWN))
        twice = json.dumps(good).replace("{", '{"deployment_id": "' + UNIQUE + '", ', 1)
        self.assertFalse(P.is_job_record("deployment.json", twice, KNOWN), "a repeated field hides its first value")

    def test_records_written_by_the_code_have_the_form(self):
        import datetime as dt
        sys.path.insert(0, str(ROOT / "lifecycle"))
        from pdr_lifecycle import cleanup as C
        from pdr_lifecycle import lease as L
        plan = {"deployment_id": self.DEP, "generated_at": dt.datetime.now(dt.UTC).isoformat(), "eligible": ["a", "b"],
                "digest": "0" * 64}
        self.assertTrue(P.is_job_record("handoff.json", json.dumps(C.handoff(plan, "ab" * 32)), KNOWN))
        lease = L.Lease(None, self.DEP, L.Holder("cleanup", "1", 60), 60, 10)
        lease._record = {"generation": 1}
        self.assertTrue(P.is_job_record("ownership.json", json.dumps(lease.ownership()), KNOWN))


class CommandTest(BarrierCase):
    def run_it(self, *paths):
        return subprocess.run([sys.executable, str(ROOT / "tools/security/sanitize.py"), *map(str, paths)], cwd=self.tmp,
                              env={**ENV, "RUNNER_TEMP": str(self.tmp / "runner")}, capture_output=True, text=True)

    def test_success_and_refusal(self):
        self.put("a.log", PLAIN)
        r = self.run_it(self.src, "--report", self.src / "sanitize.json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(set(self.published(self.src)), {"a.log", "sanitize.json"})
        self.assertNoValue({**self.published(self.src), "output": (r.stdout + r.stderr).encode()})
        self.assertEqual(list((self.tmp / "runner").iterdir()), [])
        self.put("b.log", PLAIN)
        self.put("bad.bin", b"\xff\x00")
        r = self.run_it(self.src, "--report", self.src / "sanitize.json")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(set(self.published(self.src)), {P.NOTICE})
        self.assertNoValue({"output": (r.stdout + r.stderr).encode()})

    def test_a_kept_cleanup_record_lets_the_cleanup_go_on(self):
        self.put("plan/handoff.json", json.dumps(CleanupTest.RECORDS["plan/handoff.json"]))
        self.put("plan/bad.bin", b"\xff\x00")
        r = self.run_it(self.src)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("::warning::withheld", r.stdout)
        self.assertEqual(set(self.published(self.src)), {"plan/handoff.json", P.NOTICE})


class WorkflowTest(unittest.TestCase):
    """Every upload of a job that can reach AWS takes a directory only the barrier fills."""

    def test_uploads_behind_the_barrier(self):
        checked = 0
        files = [*sorted((ROOT / ".github/workflows").glob("*.yml")), *sorted((ROOT / "infra/github").glob("*/*.yml"))]
        for path in files:
            for job in re.split(r"(?m)^  (?=[\w-]+:$)", path.read_text())[1:]:
                if "configure-aws-credentials@" not in job:
                    continue
                before, *uploads = job.split("actions/upload-artifact@")
                for block in uploads:
                    where = re.search(r"path: (\S+)", block)[1]
                    name = f"{path.relative_to(ROOT)}: {job.split(':')[0]}: {where}"
                    if where.startswith("out/"):
                        self.assertRegex(before, r"run: python tools/lifecycle/campaign\.py |\n +python tools/lifecycle/campaign\.py ", name)
                        self.assertNotRegex(before, r"(?:>|cp |tee ).*\bout/", name)
                    else:
                        self.assertEqual(where, "publish/", name)
                        self.assertIn("python tools/security/sanitize.py publish ", before, name)
                    checked += 1
        self.assertGreaterEqual(checked, 12)


if __name__ == "__main__":
    unittest.main()
