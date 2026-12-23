"""The SMART client keys on AWS (A-58, D-68): the init container, the writer, the key sets.

- KeyInitTest: adapters/pdr_adapters/key_init.py run as the init container runs it (python -I, the
  secrets in its environment): files and modes, a missing or invalid key stops it with nothing
  written and nothing of the value printed. Synthetic keys made here; needs cryptography.
- StoreTest: smart_keys.store, stage and promote against moto's Secrets Manager (in process):
  secrets created empty (as Terraform does), the same keys stored twice make one version, a staged
  key is not current until promoted. Needs moto.
- RegistrationTest: a second public key added to and removed from a client's registration.
- SpecTest (standard library): infra/smart-keys.json against pdr-step's steps and, when the
  prepared upstream exists, against the client ids each upstream program uses.
- StepTest: pdr-step with PDR_SMART_KEYS=volume does not remake fhir-clients; the writer's
  post-step failing fails the step.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))

from pdr_adapters import key_init, smart_keys
from pdr_adapters.step import STEPS

KEY_INIT = ROOT / "adapters" / "pdr_adapters" / "key_init.py"
SPEC = json.loads((ROOT / "infra" / "smart-keys.json").read_text())
UP = ROOT / ".build" / "upstream"

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa

    HAVE_CRYPTO = True
except ImportError:  # the unit job has the standard library only
    HAVE_CRYPTO = False

try:
    import boto3
    from moto import mock_aws

    HAVE_MOTO = True
except ImportError:
    HAVE_MOTO = False


LABEL = "PRIVATE KEY"  # built, so the repository check does not take the fixture for a key


def pem(key=None, password: bytes | None = None) -> str:
    key = key or ec.generate_private_key(ec.SECP384R1())
    enc = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc).decode()


def body(value: str) -> list[str]:
    """Pieces of a PEM's base64 body: none may appear in any output."""
    return [line for line in value.splitlines() if line and not line.startswith("-----")]


def run_init(root: Path, *args: str, env: dict | None = None):
    e = {k: v for k, v in os.environ.items() if not k.startswith("PDR_KEY_")}
    e.update(env or {})
    return subprocess.run([sys.executable, "-I", str(KEY_INIT), "--root", str(root), *args],
                          env=e, capture_output=True, text=True, timeout=60)


@unittest.skipUnless(HAVE_CRYPTO, "needs cryptography (adapters job)")
class KeyInitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "fhir_auth"
        self.root.mkdir(mode=0o700)

    def tearDown(self):
        for d, _, _ in os.walk(self.tmp.name):
            os.chmod(d, 0o700)
        self.tmp.cleanup()

    def assertNothingLeaked(self, r, *values):
        out = r.stdout + r.stderr
        for v in values:
            for piece in body(v):
                self.assertNotIn(piece, out)
            self.assertNotIn("PRIVATE KEY", out)

    def test_read_access_writes_read_only_files(self):
        k1, k2 = pem(), pem()
        r = run_init(self.root,
                     "--file", "PDR_KEY_GATEWAY_PATIENT_ACCESS=gateway/gateway-patient-access.pem",
                     "--file", "PDR_KEY_GATEWAY_PROVIDER_ACCESS=gateway/gateway-provider-access.pem",
                     env={"PDR_KEY_GATEWAY_PATIENT_ACCESS": k1, "PDR_KEY_GATEWAY_PROVIDER_ACCESS": k2})
        self.assertEqual(r.returncode, 0, r.stderr)
        f = self.root / "gateway" / "gateway-patient-access.pem"
        self.assertEqual(f.read_text(), k1)
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o400)
        self.assertEqual(stat.S_IMODE((self.root / "gateway").stat().st_mode), 0o500)
        self.assertEqual(f.stat().st_uid, os.getuid())  # the reading container runs as the same user
        lines = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual(lines[-1], {"key_init": "done", "files": 2})
        tp = key_init.thumbprint(serialization.load_pem_private_key(k1.encode(), None))
        self.assertIn(tp, [x.get("thumbprint") for x in lines])
        self.assertNothingLeaked(r, k1, k2)
        self.assertFalse(list(self.root.rglob(".*.tmp")))

    def test_missing_key_stops_with_nothing_written(self):
        r = run_init(self.root,
                     "--file", "PDR_KEY_ADMIN_PATIENT_ACCESS=keys/admin-patient-access.pem",
                     "--file", "PDR_KEY_ADMIN_PROVIDER_ACCESS=keys/admin-provider-access.pem",
                     env={"PDR_KEY_ADMIN_PATIENT_ACCESS": pem()})
        self.assertEqual(r.returncode, key_init.INVALID)
        self.assertIn("PDR_KEY_ADMIN_PROVIDER_ACCESS: not set", r.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_invalid_keys_stop_without_their_content(self):
        good = pem()
        bad = {
            "garbage": "\n".join([f"-----BEGIN {LABEL}-----", "Tm90QUtleUF0QWxsQnV0U2VjcmV0VGV4dA==", f"-----END {LABEL}-----", ""]),
            "rsa": pem(rsa.generate_private_key(public_exponent=65537, key_size=2048)),
            "p256": pem(ec.generate_private_key(ec.SECP256R1())),
            "encrypted": pem(password=b"pw"),
            "two keys": good + pem(),
            "not pem": "secret-but-not-a-key",
        }
        for label, value in bad.items():
            with self.subTest(label):
                r = run_init(self.root,
                             "--file", "PDR_KEY_A=keys/a.pem", "--file", "PDR_KEY_B=keys/b.pem",
                             env={"PDR_KEY_A": good, "PDR_KEY_B": value})
                self.assertEqual(r.returncode, key_init.INVALID, r.stderr)
                self.assertIn("PDR_KEY_B", r.stderr)
                self.assertNotIn(value.strip(), r.stdout + r.stderr)
                self.assertNothingLeaked(r, value, good)
                self.assertEqual(list(self.root.iterdir()), [], "a valid key was written before the invalid one")

    def test_bundle_of_provider_keys(self):
        pattern = SPEC["secrets"]["providers"]["pattern"]
        keys = {"provider-a1": pem(), "provider-b2": pem()}
        r = run_init(self.root, "--bundle", "PDR_KEY_PROVIDERS=keys", "--pattern", pattern,
                     env={"PDR_KEY_PROVIDERS": json.dumps(keys)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(p.name for p in (self.root / "keys").iterdir()), ["provider-a1.pem", "provider-b2.pem"])
        self.assertNothingLeaked(r, *keys.values())
        for evil in ("../escape", "provider-../x", "admin-patient-access", "provider-a/b"):
            with self.subTest(evil):
                r = run_init(Path(self.tmp.name) / "other", "--bundle", "PDR_KEY_PROVIDERS=keys",
                             "--pattern", pattern, env={"PDR_KEY_PROVIDERS": json.dumps({evil: pem()})})
                self.assertEqual(r.returncode, key_init.INVALID)
                self.assertFalse((Path(self.tmp.name) / "other").exists())

    def test_paths_stay_under_the_root(self):
        for rel in ("../x.pem", "/etc/x.pem"):
            with self.subTest(rel):
                r = run_init(self.root, "--file", f"PDR_KEY_X={rel}", env={"PDR_KEY_X": pem()})
                self.assertEqual(r.returncode, key_init.INVALID)

    def test_upstream_reads_the_file_as_its_own(self):
        # the gateway's Revocation.assertion(): jwt.encode(..., key_path.read_bytes(), "ES384")
        try:
            import jwt
        except ImportError:
            self.skipTest("needs pyjwt")
        k = pem()
        r = run_init(self.root, "--file", "PDR_KEY_G=gateway/g.pem", env={"PDR_KEY_G": k})
        self.assertEqual(r.returncode, 0, r.stderr)
        token = jwt.encode({"iss": "g"}, (self.root / "gateway" / "g.pem").read_bytes(), algorithm="ES384")
        pub = serialization.load_pem_private_key(k.encode(), None).public_key()
        self.assertEqual(jwt.decode(token, pub, algorithms=["ES384"])["iss"], "g")


@unittest.skipUnless(HAVE_CRYPTO and HAVE_MOTO, "needs cryptography and moto (adapters job)")
class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for env in ("AWS_ENDPOINT_URL", "AWS_PROFILE"):
            os.environ.pop(env, None)
        os.environ.update({"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing", "AWS_DEFAULT_REGION": "us-east-1"})
        self.mock = mock_aws()
        self.mock.start()
        self.sm = boto3.client("secretsmanager")
        self.arns = {name: self.sm.create_secret(Name=f"pdr-test/smart/{name}")["ARN"]
                     for name in SPEC["secrets"]}

    def tearDown(self):
        self.mock.stop()
        self.tmp.cleanup()

    def write(self, rel: str, value: str):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(value)

    def test_store_makes_one_version_per_key_set(self):
        keys = {"keys/admin-patient-access.pem": pem(), "gateway/gateway-patient-access.pem": pem(),
                "keys/provider-p1.pem": pem(), "keys/provider-p2.pem": pem()}
        for rel, v in keys.items():
            self.write(rel, v)
        report = smart_keys.store(self.root, self.arns, SPEC, self.sm)
        self.assertEqual(sorted(r["secret"] for r in report), ["admin-patient-access", "gateway-patient-access", "providers"])
        self.assertNotIn("PRIVATE KEY", json.dumps(report))
        got = self.sm.get_secret_value(SecretId=self.arns["gateway-patient-access"])
        self.assertEqual(got["SecretString"], keys["gateway/gateway-patient-access.pem"])
        bundle = json.loads(self.sm.get_secret_value(SecretId=self.arns["providers"])["SecretString"])
        self.assertEqual(sorted(bundle), ["provider-p1", "provider-p2"])
        # untouched secrets stay without a value (a task that needs one does not start)
        with self.assertRaises(self.sm.exceptions.ResourceNotFoundException):
            self.sm.get_secret_value(SecretId=self.arns["failure-check"])
        # the same keys again: the same versions (request token from the public keys)
        again = smart_keys.store(self.root, self.arns, SPEC, self.sm)
        self.assertEqual({r["secret"]: r["version"] for r in report}, {r["secret"]: r["version"] for r in again})
        versions = self.sm.list_secret_version_ids(SecretId=self.arns["admin-patient-access"])["Versions"]
        self.assertEqual(len(versions), 1)

    def test_c1_the_keys_of_every_provider_fit_one_secret_and_come_back(self):
        # 300 providers at 1x (docs/results.md upstream): their PEM files alone are about 100 KB
        key = pem()
        (self.root / "keys").mkdir()
        for i in range(300):
            (self.root / "keys" / f"provider-PRV{i:07d}.pem").write_text(key)
        pems = {p.stem: p.read_text() for p in (self.root / "keys").glob("provider-*.pem")}
        self.assertGreater(len(json.dumps(pems).encode()), key_init.MAX_SECRET_BYTES)
        value, prints = smart_keys.secret_values(self.root, SPEC)["providers"]
        self.assertLess(len(value.encode()), key_init.MAX_SECRET_BYTES / 2)
        self.assertEqual(len(prints), len(pems))
        self.assertEqual({c: key_init.expand(c, v) for c, v in json.loads(value).items()}, pems)

    def test_c1_a_damaged_compact_key_is_refused_unshown(self):
        for bad in ("p384:", "p384:AAAA", "p384:" + "!" * 64, "p384:" + "A" * 64):
            with self.subTest(bad), self.assertRaises(key_init.KeyError_) as e:
                key_init.expand("X", bad)
            self.assertNotIn(bad[5:] or "p384:", str(e.exception))

    def test_unknown_or_missing_arns_refused(self):
        self.write("keys/admin-patient-access.pem", pem())
        with self.assertRaises(ValueError):
            smart_keys.store(self.root, {**self.arns, "other": "arn"}, SPEC, self.sm)
        with self.assertRaises(ValueError):
            smart_keys.store(self.root, {"failure-check": self.arns["failure-check"]}, SPEC, self.sm)

    def test_an_invalid_key_file_is_not_stored(self):
        self.write("keys/admin-patient-access.pem", "not a key")
        with self.assertRaises(key_init.KeyError_):
            smart_keys.store(self.root, self.arns, SPEC, self.sm)
        with self.assertRaises(self.sm.exceptions.ResourceNotFoundException):
            self.sm.get_secret_value(SecretId=self.arns["admin-patient-access"])

    def current(self, arn: str) -> str:
        # moto 5.2.7 keeps answering GetSecretValue (no version) with the first version after
        # UpdateSecretVersionStage, although DescribeSecret shows AWSCURRENT moved: read the version
        # the stages name. ECS injects AWSCURRENT; that it receives the promoted version is checked
        # on AWS (docs/15, section 10).
        stages = self.sm.describe_secret(SecretId=arn)["VersionIdsToStages"]
        version = next(v for v, st in stages.items() if "AWSCURRENT" in st)
        return self.sm.get_secret_value(SecretId=arn, VersionId=version)["SecretString"]

    def test_staged_key_is_current_only_after_promotion(self):
        old, new = pem(), pem()
        self.write("gateway/gateway-provider-access.pem", old)
        smart_keys.store(self.root, self.arns, SPEC, self.sm)
        arn = self.arns["gateway-provider-access"]
        self.write("gateway/gateway-provider-access.pem", new)
        staged = smart_keys.stage(self.root, "gateway-provider-access", self.arns, SPEC, self.sm)
        self.assertEqual(self.current(arn), old)
        self.assertEqual(self.sm.get_secret_value(SecretId=arn, VersionStage="AWSPENDING")["SecretString"], new)
        moved = smart_keys.promote("gateway-provider-access", staged["version"], self.arns, self.sm)
        self.assertIsNotNone(moved["previous"])
        self.assertEqual(self.current(arn), new)
        self.assertEqual(self.sm.get_secret_value(SecretId=arn, VersionStage="AWSPREVIOUS")["SecretString"], old)
        self.assertEqual(smart_keys.promote("gateway-provider-access", staged["version"], self.arns, self.sm)["previous"],
                         staged["version"])  # promoting again changes nothing


@unittest.skipUnless(HAVE_CRYPTO, "needs cryptography (adapters job)")
class RegistrationTest(unittest.TestCase):
    def test_register_then_retire_a_key(self):
        with tempfile.TemporaryDirectory() as d:
            old, new = pem(), pem()
            clients = Path(d) / "clients.json"
            reg = {"client_id": "gateway-provider-access", "type": "backend", "api": "provider-access",
                   "role": "resource-server", "scopes": [], "jwks": {"keys": [smart_keys.public_jwk("gateway-provider-access", old)]}}
            clients.write_text(json.dumps({"clients": [{"client_id": "patient-app", "type": "public"}, reg]}))
            t_old = smart_keys.jwk_thumbprint(reg["jwks"]["keys"][0])
            both = smart_keys.register_key(clients, "gateway-provider-access", new)
            self.assertEqual(len(both), 2)
            self.assertEqual(smart_keys.register_key(clients, "gateway-provider-access", new), both)  # idempotent
            left = smart_keys.retire_key(clients, "gateway-provider-access", t_old)
            self.assertEqual(left, [b for b in both if b != t_old])
            with self.assertRaises(ValueError):  # never the last key
                smart_keys.retire_key(clients, "gateway-provider-access", left[0])
            with self.assertRaises(ValueError):
                smart_keys.register_key(clients, "patient-app", new)
            self.assertNotIn("PRIVATE", clients.read_text())


# The client ids each upstream program uses (literal names; f"provider-{...}" -> the providers bundle).
PROGRAMS = {
    "fhir-clients": ["fhir/auth/clients.py"],
    "fhir-publish": ["fhir/publish.py"],
    "fhir-publish-check": ["fhir/publish_check.py", "fhir/publish.py"],  # publish.SERVERS' admin clients
    "fhir-reference-audit": ["fhir/publish.py"],  # f"admin-{server}" of both destinations: the publishers' clients
    "fhir-api-check": ["fhir/api_check.py"],
    "fhir-prior-auth-check": ["fhir/prior_auth_check.py"],
    "fhir-provider-api-check": ["fhir/provider_api_check.py"],
    "fhir-security-check": ["fhir/security_check.py"],
    "fhir-failure-check": ["fhir/failure_check.py"],
}
FIXED = sorted(n for n, s in SPEC["secrets"].items() if "file" in s)


def used_keys(paths: list[Path]) -> set[str]:
    text = "".join(p.read_text() for p in paths)
    found = {n for n in FIXED if re.search(rf"[\"']{re.escape(n)}[\"']", text)}
    if re.search(r"f[\"']provider-\{", text) or "provider-{p}" in text:
        found.add("providers")
    return found


class SpecTest(unittest.TestCase):
    def test_families_name_known_steps_and_secrets(self):
        seen: dict[str, str] = {}
        for fam, d in SPEC["families"].items():
            self.assertTrue(set(d["secrets"]) <= set(SPEC["secrets"]), fam)
            self.assertIn(d["access"], ("read", "write"))
            for step in d["steps"]:
                self.assertIn(step, STEPS, f"{fam}: {step} is not a pdr-step step")
                self.assertNotIn(step, seen, f"{step} in two families")
                seen[step] = fam

    def test_one_family_per_key_set(self):
        sets = [frozenset(d["secrets"]) for d in SPEC["families"].values()]
        self.assertEqual(len(sets), len(set(sets)), "two families hold the same key set: they must share one")

    def test_only_the_writer_writes_and_it_holds_every_key(self):
        writers = [f for f, d in SPEC["families"].items() if d["access"] == "write"]
        self.assertEqual(writers, ["smart-clients"])
        self.assertEqual(set(SPEC["families"]["smart-clients"]["secrets"]), set(SPEC["secrets"]))
        self.assertEqual(SPEC["families"]["smart-clients"]["steps"], ["fhir-clients"])

    def test_general_families_hold_no_key(self):
        for fam in ("pipeline", "utility", "load"):
            self.assertNotIn(fam, SPEC["families"])

    def test_gateway_keys_only_where_used(self):
        holders = {f for f, d in SPEC["families"].items() if any(s.startswith("gateway-") for s in d["secrets"])}
        self.assertEqual(holders, {"smart-clients", "smart-security", "api"})
        self.assertNotIn("gateway-patient-access", SPEC["families"]["smart-security"]["secrets"])

    @unittest.skipUnless(UP.exists(), "needs the prepared upstream (tools/upstream/prepare.sh)")
    def test_key_sets_match_upstream_programs(self):
        for step, programs in PROGRAMS.items():
            fam = smart_keys.family_of(step, SPEC)
            expected = set(SPEC["families"][fam]["secrets"])
            got = used_keys([UP / p for p in programs])
            if step == "fhir-security-check":
                got.add("gateway-provider-access")  # GATEWAY_KEYS / f"{client_id}.pem" with gateway-provider-access
            with self.subTest(step):
                self.assertEqual(got, expected)
        # the gateways read gateway-<api>.pem, one per API (fhir/gateway/gateway.py)
        self.assertIn('f"data/fhir_auth/gateway/gateway-{args.api}.pem"', (UP / "fhir/gateway/gateway.py").read_text())


FAKE = """\
.PHONY: fhir-clients fhir-publish
fhir-clients:
\t@touch $(OUT)/clients-ran
fhir-publish: fhir-clients
\t@touch $(OUT)/publish-ran
"""


class StepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.up = Path(self.tmp.name) / "up"
        self.up.mkdir()
        (self.up / "Makefile").write_text(FAKE)

    def tearDown(self):
        self.tmp.cleanup()

    def step(self, name, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith("PDR_SMART")}
        e.update(PDR_UPSTREAM_DIR=str(self.up), PDR_RESULTS_DIR=str(Path(self.tmp.name) / "results"),
                 PDR_DBT_LOCK="off", OUT=self.tmp.name, **env)
        return subprocess.run([str(ROOT / "adapters" / "bin" / "pdr-step"), name], env=e,
                              capture_output=True, text=True, timeout=60)

    def test_volume_keys_do_not_remake_fhir_clients(self):
        r = self.step("fhir-publish", PDR_SMART_KEYS="volume")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((Path(self.tmp.name) / "publish-ran").exists())
        self.assertFalse((Path(self.tmp.name) / "clients-ran").exists())
        r = self.step("fhir-publish")  # upstream's own files: unchanged behaviour
        self.assertTrue((Path(self.tmp.name) / "clients-ran").exists())

    def test_writer_without_secrets_is_a_configuration_error(self):
        r = self.step("fhir-clients", PDR_SMART_KEYS="volume")
        self.assertEqual(r.returncode, 2)
        self.assertIn("PDR_SMART_SECRETS", r.stderr)
        self.assertEqual(self.step("fhir-clients", PDR_SMART_KEYS="other").returncode, 2)

    def test_writer_post_step_failure_fails_the_step(self):
        r = self.step("fhir-clients", PDR_SMART_KEYS="volume", PDR_SMART_SECRETS=json.dumps({"no-such-secret": "x"}))
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("keys not stored", r.stderr)


if __name__ == "__main__":
    unittest.main()
