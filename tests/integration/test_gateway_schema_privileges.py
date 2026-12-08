"""The privileges the gateways' start-up DDL needs on the legacy database (A-48, D-64).

Upstream v3.7.0's gateways run `CREATE SCHEMA IF NOT EXISTS` for bulk_export and p2p_consent
(fhir/gateway/export_jobs.py, items 9.1 and 9.2) and pas_notify (fhir/gateway/prior_auth.py, since
v3.5.0) every time they start. The question D-64 asked: does creating those schemas beforehand,
owned by the application role, spare that role CREATE on the database? Measured: no. PostgreSQL
checks CREATE on the database before it looks for the schema, so the statement fails even when the
schema exists. The application role therefore keeps the database (as its owner, bootstrap.sh and
the rds module), as it has since v3.5.0. Both outcomes are tested, so a change in PostgreSQL's
behaviour or in upstream's DDL shows here.

Needs PDR_INTEGRATION=1, PDR_TEST_LEGACY_ADMIN (superuser DSN, dbname=postgres), psycopg and the
fetched upstream (.upstream).
"""

from __future__ import annotations

import ast
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENABLED = os.environ.get("PDR_INTEGRATION") == "1"
DB = "pdr_gateway_schema_it"
ROLE = "pdr_gateway_schema_it"
SCHEMAS = ("bulk_export", "p2p_consent", "pas_notify")


def upstream_constant(path: Path, name: str) -> str:
    """A module-level string constant of upstream's code, read without importing it."""
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise LookupError(f"{name} not in {path}")


def gateway_ddl() -> str:
    gw = ROOT / ".upstream" / "fhir" / "gateway"
    ddl = upstream_constant(gw / "export_jobs.py", "SCHEMA")
    for s in SCHEMAS:
        if s != "pas_notify":
            assert f"CREATE SCHEMA IF NOT EXISTS {s};" in ddl, s  # upstream's DDL as assessed
    return ddl


@unittest.skipUnless(ENABLED, "set PDR_INTEGRATION=1 (needs PostgreSQL)")
class GatewaySchemaPrivilegesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        cls.admin = os.environ["PDR_TEST_LEGACY_ADMIN"]
        cls.password = "it-" + os.urandom(8).hex()
        with psycopg.connect(cls.admin, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
            c.execute(f"DROP ROLE IF EXISTS {ROLE}")
            c.execute(f"CREATE ROLE {ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{cls.password}'")
        cls.db_admin = cls.admin.replace("dbname=postgres", f"dbname={DB}")
        user = next(p for p in cls.admin.split() if p.startswith("user="))
        cls.app = cls.db_admin.replace(user, f"user={ROLE}")
        if "password=" in cls.app:
            cls.app = " ".join(p for p in cls.app.split() if not p.startswith("password="))
        cls.app += f" password={cls.password}"

    @classmethod
    def tearDownClass(cls):
        import psycopg
        with psycopg.connect(cls.admin, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
            c.execute(f"DROP ROLE IF EXISTS {ROLE}")

    def database(self, owner: str):
        import psycopg
        with psycopg.connect(self.admin, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
            c.execute(f"CREATE DATABASE {DB} OWNER {owner}")
        with psycopg.connect(self.db_admin, autocommit=True) as c:
            c.execute(f"REVOKE CREATE ON DATABASE {DB} FROM PUBLIC")
            c.execute(f"GRANT CONNECT, TEMPORARY ON DATABASE {DB} TO {ROLE}")
            return c.execute(f"SELECT has_database_privilege('{ROLE}', '{DB}', 'CREATE')").fetchone()[0]

    def run_ddl(self):
        import psycopg
        with psycopg.connect(self.app) as c:
            c.execute(gateway_ddl())
            c.execute("CREATE SCHEMA IF NOT EXISTS pas_notify")

    def test_1_schemas_provisioned_beforehand_do_not_spare_create(self):
        import psycopg
        admin_user = next(p for p in self.admin.split() if p.startswith("user=")).split("=", 1)[1]
        self.assertFalse(self.database(owner=admin_user))
        with psycopg.connect(self.db_admin, autocommit=True) as c:
            for s in SCHEMAS:
                c.execute(f"CREATE SCHEMA {s} AUTHORIZATION {ROLE}")
        with self.assertRaises(psycopg.errors.InsufficientPrivilege) as e:
            self.run_ddl()
        self.assertIn("permission denied for database", str(e.exception))

    def test_2_the_owner_runs_it_and_again(self):
        import psycopg
        self.assertTrue(self.database(owner=ROLE))
        self.run_ddl()
        self.run_ddl()  # every gateway start runs it again
        with psycopg.connect(self.app) as c:
            got = {r[0] for r in c.execute("SELECT schemaname FROM pg_tables WHERE schemaname = ANY(%s)",
                                           [list(SCHEMAS)])}
        self.assertEqual(got, {"bulk_export", "p2p_consent"})  # pas_notify's tables are prior_auth.py's


if __name__ == "__main__":
    unittest.main()
