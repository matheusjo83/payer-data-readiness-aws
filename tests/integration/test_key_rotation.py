"""A planned rotation of a gateway key, end to end on upstream's code (A-58, D-68; docs/15, section 10).

What runs, and what stands in for AWS:

- upstream's SMART authorization server (.build/upstream/fhir/auth/server.py) on PostgreSQL, with a
  registration file holding the Provider Access gateway's public key(s);
- the gateway's own call to the server (fhir/gateway/smart.py, Revocation.refresh: a client
  assertion signed with the key file, POST /revocations), the functional call of each check;
- Secrets Manager: moto, in process (the writer stores and stages, the promotion moves AWSCURRENT);
- an ECS task start: key_init.py run as the init container runs it, with the AWSCURRENT value in its
  environment (what ECS injects), writing a fresh volume directory; a replacement task is a new
  directory, the running task keeps its own.

The sequence (upstream's server accepts an assertion signed by any key in the client's jwks):
stage the new key -> register its public key next to the old one -> promote it to AWSCURRENT ->
replace the task (the new task receives the new key, its call succeeds; the old task still works)
-> retire the old public key (the old task's call is refused, the new one's succeeds).

Not covered here (ECS only): the service replacing a task and its health checks, the execution
role's GetSecretValue at task start, the volume's ownership on Fargate. Needs PDR_INTEGRATION=1,
PDR_TEST_LEGACY_ADMIN (a PostgreSQL role that may create databases), .build/upstream, psycopg,
pyjwt, cryptography and moto.
"""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UP = ROOT / ".build" / "upstream"
KEY_INIT = ROOT / "adapters" / "pdr_adapters" / "key_init.py"
ENABLED = os.environ.get("PDR_INTEGRATION") == "1"
DB = "pdr_key_rotation"
CLIENT = "gateway-provider-access"
sys.path.insert(0, str(ROOT / "adapters"))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def new_pem() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    return ec.generate_private_key(ec.SECP384R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


@unittest.skipUnless(ENABLED and UP.exists(), "set PDR_INTEGRATION=1 after prepare.sh (needs PostgreSQL)")
class GatewayKeyRotationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from moto import mock_aws
        from pdr_adapters import key_init, smart_keys

        cls.key_init, cls.smart_keys = key_init, smart_keys
        admin = os.environ["PDR_TEST_LEGACY_ADMIN"]
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
            c.execute(f"CREATE DATABASE {DB}")
        cls.admin, cls.dsn = admin, admin.replace("dbname=postgres", f"dbname={DB}")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)

        for env in ("AWS_ENDPOINT_URL", "AWS_PROFILE"):
            os.environ.pop(env, None)
        os.environ.update({"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing", "AWS_DEFAULT_REGION": "us-east-1"})
        cls.mock = mock_aws()
        cls.mock.start()
        import boto3

        cls.sm = boto3.client("secretsmanager")
        cls.spec = smart_keys.load_spec()
        cls.arns = {CLIENT: cls.sm.create_secret(Name=f"pdr-test/smart/{CLIENT}")["ARN"]}

        # The writer (fhir-clients) made the first key: stored, registered.
        cls.writer = cls.dir / "writer"
        cls.old = new_pem()
        cls.write_key(cls.old)
        smart_keys.store(cls.writer, cls.arns, cls.spec, cls.sm)
        cls.clients = cls.dir / "clients.json"
        cls.clients.write_text(json.dumps({"clients": [{
            "client_id": CLIENT, "type": "backend", "api": "provider-access", "role": "resource-server", "scopes": [],
            "jwks": {"keys": [smart_keys.public_jwk(CLIENT, cls.old)]}}]}, indent=1))

        port = free_port()
        cls.url = f"http://127.0.0.1:{port}"
        cls.log = open(cls.dir / "auth.log", "w")  # noqa: SIM115 - closed in tearDownClass
        cls.server = subprocess.Popen(
            [sys.executable, str(UP / "fhir" / "auth" / "server.py"), "--port", str(port), "--clients", str(cls.clients),
             "--public-url", cls.url, "--dsn", cls.dsn], cwd=cls.dir, stdout=cls.log, stderr=subprocess.STDOUT)
        for _ in range(120):
            try:
                with urllib.request.urlopen(f"{cls.url}/jwks", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("the authorization server did not start: " + (cls.dir / "auth.log").read_text()[-2000:])

        spec = importlib.util.spec_from_file_location("upstream_smart", UP / "fhir" / "gateway" / "smart.py")
        cls.smart = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.smart)

    @classmethod
    def tearDownClass(cls):
        import psycopg

        cls.server.terminate()
        cls.server.wait(timeout=30)
        cls.log.close()
        cls.mock.stop()
        for d, _, _ in os.walk(cls.tmp.name):
            os.chmod(d, 0o700)
        cls.tmp.cleanup()
        with psycopg.connect(cls.admin, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")

    @classmethod
    def write_key(cls, pem: str) -> None:
        p = cls.writer / "gateway" / f"{CLIENT}.pem"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(pem)

    def current_value(self) -> str:
        # The AWSCURRENT value, as ECS injects it (read by the version the stages name: moto keeps
        # answering an unversioned GetSecretValue with the first version after a promotion).
        stages = self.sm.describe_secret(SecretId=self.arns[CLIENT])["VersionIdsToStages"]
        version = next(v for v, st in stages.items() if "AWSCURRENT" in st)
        return self.sm.get_secret_value(SecretId=self.arns[CLIENT], VersionId=version)["SecretString"]

    def start_task(self, name: str) -> tuple[Path, str]:
        """An API task start: the init container with the injected secret; returns (key file, thumbprint)."""
        root = self.dir / name
        root.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("PDR_KEY_")}
        env["PDR_KEY_GATEWAY_PROVIDER_ACCESS"] = self.current_value()
        r = subprocess.run([sys.executable, "-I", str(KEY_INIT), "--root", str(root),
                            "--file", f"PDR_KEY_GATEWAY_PROVIDER_ACCESS=gateway/{CLIENT}.pem"],
                           env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("PRIVATE KEY", r.stdout + r.stderr)
        tp = next(json.loads(x)["thumbprint"] for x in r.stdout.splitlines() if "thumbprint" in x)
        return root / "gateway" / f"{CLIENT}.pem", tp

    def call(self, key: Path) -> bool:
        """The gateway's functional call to the server with its key file (upstream's code)."""
        rev = self.smart.Revocation("introspect", self.url, f"{self.url}/token", CLIENT, key)
        return rev.refresh()

    def thumb(self, pem: str) -> str:
        return self.key_init.thumbprint(self.key_init.check_pem("x", pem))

    def test_planned_rotation(self):
        task1, tp1 = self.start_task("task-1")
        self.assertEqual(tp1, self.thumb(self.old))
        self.assertTrue(self.call(task1), "the first task's call with the stored key")

        # 1. The writer makes the new key and stages it: tasks started now still receive the old one.
        new = new_pem()
        self.write_key(new)
        staged = self.smart_keys.stage(self.writer, CLIENT, self.arns, self.spec, self.sm)
        _, tp_early = self.start_task("task-early")
        self.assertEqual(tp_early, tp1, "a staged key must not reach a task before its promotion")

        # 2. Its public key registered next to the old one (the server reloads the file on change).
        registered = self.smart_keys.register_key(self.clients, CLIENT, new)
        self.assertEqual(set(registered), {tp1, self.thumb(new)})
        self.assertTrue(self.call(task1), "the running task keeps working while both keys are registered")

        # 3. Promoted; 4. the task replaced: the new task receives the new key, its call succeeds.
        self.smart_keys.promote(CLIENT, staged["version"], self.arns, self.sm)
        task2, tp2 = self.start_task("task-2")
        self.assertEqual(tp2, self.thumb(new))
        self.assertTrue(self.call(task2), "the replacement task's call with the new key")
        self.assertTrue(self.call(task1), "the old task, until it stops, still works")

        # 5. The old public key retired: the old key is refused, the new one accepted.
        self.assertEqual(self.smart_keys.retire_key(self.clients, CLIENT, tp1), [tp2])
        deadline = time.time() + 15  # the server's client cache (KEYS_CACHE_SECONDS) at most
        while self.call(task1) and time.time() < deadline:
            time.sleep(1)
        self.assertFalse(self.call(task1), "an assertion signed with the retired key must be refused")
        self.assertTrue(self.call(task2))
        self.assertNotIn("PRIVATE KEY", (self.dir / "auth.log").read_text())


if __name__ == "__main__":
    unittest.main()
