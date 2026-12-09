"""The functional checks of smart_auth and access_audit (A-60, D-68), on upstream's own DDL.

Both schemas are left out of the equivalence digests; tools/equivalence/snapshot.py state_checks()
checks them instead. Here: empty schemas, a correct state (keys rotated as upstream's security
check does, a token with a jti, an audited request) and a leak (a token in an audit row, a request
without its jti) each give the expected facts. Upstream's modules are imported from the prepared
copy (.build/upstream). Needs PDR_INTEGRATION=1, PDR_TEST_CATALOG (any PostgreSQL 16 database the
role may create schemas in), psycopg and cryptography. Skipped otherwise.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UP = ROOT / ".build" / "upstream"
ENABLED = os.environ.get("PDR_INTEGRATION") == "1"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(ENABLED and UP.exists(), "set PDR_INTEGRATION=1 after prepare.sh (needs PostgreSQL)")
class StateChecksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg

        cls.psycopg = psycopg
        cls.dsn = os.environ["PDR_TEST_CATALOG"]
        os.environ["LEGACY_PG_DSN"] = cls.dsn
        cls.snapshot = load("pdr_snapshot", ROOT / "tools" / "equivalence" / "snapshot.py")
        cls.store = load("upstream_auth_store", UP / "fhir" / "auth" / "store.py")
        sys.path.insert(0, str(UP / "fhir" / "gateway"))
        cls.audit = load("upstream_access_audit", UP / "fhir" / "gateway" / "access_audit.py")

    def setUp(self):
        with self.psycopg.connect(self.dsn, autocommit=True) as con:
            con.execute("DROP SCHEMA IF EXISTS smart_auth CASCADE; DROP SCHEMA IF EXISTS access_audit CASCADE")
            con.execute(self.store.SCHEMA)
            con.execute(self.audit.SCHEMA)

    tearDown = setUp

    def sql(self, statement: str, *args) -> None:
        with self.psycopg.connect(self.dsn, autocommit=True) as con:
            con.execute(statement, args or None)

    def test_empty_schemas_fail_the_facts_a_run_must_show(self):
        facts = self.snapshot.state_checks()
        self.assertNotIn("error", facts)
        self.assertFalse(facts["smart_auth"]["signing_keys_at_least_two"])
        self.assertFalse(facts["access_audit"]["rows_written"])

    def test_correct_state(self):
        st = self.store.AuthStore(self.dsn)
        st.rotate_key()
        st.rotate_key()
        self.sql("INSERT INTO smart_auth.access_token VALUES (%s, 'c', 's', 0, 1, NULL)", uuid.uuid4().hex)
        self.sql("INSERT INTO access_audit.request (at, api, client_id, token_jti, method, path, status, duration_ms) "
                 "VALUES (now(), 'provider-access', 'c', 'j1', 'GET', '/x', 200, 1)")
        facts = self.snapshot.state_checks()
        self.assertEqual(facts["smart_auth"], {
            "signing_keys_at_least_two": True, "one_active_signing_key": True, "private_keys_are_pem": True,
            "clients": 0, "refresh_tokens_stored_as_digests": True, "access_tokens_have_jti": True})
        self.assertEqual(facts["access_audit"], {
            "rows_written": True, "apis": ["provider-access"], "no_token_in_rows": True,
            "identified_requests_carry_jti": True})

    def test_token_in_an_audit_row_and_missing_jti_are_detected(self):
        self.sql("INSERT INTO access_audit.request (at, api, client_id, token_jti, method, path, query, status, "
                 "duration_ms) VALUES (now(), 'patient-access', 'c', NULL, 'GET', '/y', %s, 200, 1)",
                 "access_token=eyJabcdefghij.eyJabcdefghij.signature")
        facts = self.snapshot.state_checks()["access_audit"]
        self.assertFalse(facts["no_token_in_rows"])
        self.assertFalse(facts["identified_requests_carry_jti"])


if __name__ == "__main__":
    unittest.main()
