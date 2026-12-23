"""Unit tests of the docker shim (D-27), with fake `docker` and `psql` programs on PATH."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHIM = ROOT / "adapters" / "bin" / "docker"
sys.path.insert(0, str(ROOT / "adapters"))

from pdr_adapters import reset
from pdr_adapters.common import ConfigError, dsn_dbname, redact_dsn

FAKE = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"prog": %r, "argv": sys.argv[1:]}) + "\\n")
args = sys.argv[1:]
if %r == "psql" and any("pg_tables" in a for a in args):
    print(os.environ.get("FAKE_TABLES", "0"))
sys.exit(7 if "fail" in args else 0)
"""

LEGACY = "host=db port=5432 dbname=payer_legacy user=legacy_app password=s3cret"
CATALOG = "host=db port=5432 dbname=lakehouse user=lakehouse_app password=s3cret"


class ShimTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        fake_bin = self.dir / "fakebin"
        fake_bin.mkdir()
        for prog in ("docker", "psql"):
            p = fake_bin / prog
            p.write_text(FAKE % (prog, prog))
            p.chmod(p.stat().st_mode | stat.S_IEXEC)
        init = self.dir / "legacy_db" / "init"
        init.mkdir(parents=True)
        (init / "01_schema.sql").write_text("create table pln (pln_id varchar(10));\n")
        self.log = self.dir / "fake.jsonl"
        self.calls = self.dir / "calls.jsonl"
        self.env = {"PATH": f"{SHIM.parent}{os.pathsep}{fake_bin}{os.pathsep}/usr/bin:/bin",
                    "FAKE_LOG": str(self.log), "PDR_DOCKER_LOG": str(self.calls),
                    "LEGACY_PG_DSN": LEGACY, "LAKEHOUSE_CATALOG": CATALOG,
                    "PDR_UPSTREAM_DIR": str(self.dir), "PDR_DB_WAIT_SECONDS": "0"}

    def tearDown(self):
        self.tmp.cleanup()

    def docker(self, *args, platform="aws", **env):
        e = dict(self.env, PDR_PLATFORM=platform, **env)
        return subprocess.run(["docker", *args], env=e, capture_output=True, text=True, timeout=60)

    def fake_calls(self):
        if not self.log.exists():
            return []
        return [json.loads(l) for l in self.log.read_text().splitlines()]

    # --- local platform: the reference run is unaffected ----------------------------

    def test_local_passes_every_argument_through(self):
        args = ["stats", "--no-stream", "--format", "{{json .}}", "payer-legacy-db"]
        r = self.docker(*args, platform="local")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.fake_calls(), [{"prog": "docker", "argv": args}])

    def test_local_propagates_exit_code(self):
        self.assertEqual(self.docker("compose", "fail", platform="local").returncode, 7)

    def test_local_without_real_docker_is_a_config_error(self):
        # PATH holds only the shim and a python3 for its shebang, so no Docker CLI is reachable,
        # whether or not one is installed on this machine (it runs on runners that have Docker).
        pybin = self.dir / "pybin"
        pybin.mkdir()
        python = pybin / "python3"
        python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        python.chmod(python.stat().st_mode | stat.S_IEXEC)
        path = f"{SHIM.parent}{os.pathsep}{pybin}"
        r = self.docker("ps", platform="local", PATH=path, PDR_DOCKER_REAL="")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("no Docker CLI", r.stderr)
        self.assertEqual(self.fake_calls(), [])

    # --- aws platform ---------------------------------------------------------------

    def test_exec_psql_uses_the_dsn_and_drops_the_user(self):
        sql = "select pg_database_size('payer_legacy')"
        r = self.docker("exec", "payer-legacy-db", "psql", "-U", "legacy", "-d", "payer_legacy", "-Atc", sql)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.fake_calls(), [{"prog": "psql", "argv": [
            "-X", "-v", "ON_ERROR_STOP=1", "-d", LEGACY, "-Atc", sql]}])
        logged = self.calls.read_text()
        self.assertNotIn("s3cret", logged)

    def test_exec_psql_accepts_upstreams_on_error_stop_only(self):
        # upstream v3.6.0's legacy table digest (scripts/evidence.py)
        sql = "COPY (SELECT md5(t::text) AS h FROM mbr_mstr t ORDER BY h) TO STDOUT"
        r = self.docker("exec", "payer-legacy-db", "psql", "-U", "legacy", "-d", "payer_legacy",
                        "-v", "ON_ERROR_STOP=1", "-Atc", sql)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.fake_calls(), [{"prog": "psql", "argv": [
            "-X", "-v", "ON_ERROR_STOP=1", "-d", LEGACY, "-Atc", sql]}])
        r = self.docker("exec", "payer-legacy-db", "psql", "-v", "ON_ERROR_STOP=0", "-Atc", "select 1")
        self.assertEqual(r.returncode, 2)

    def test_exec_psql_refuses_another_database_name(self):
        r = self.docker("exec", "payer-lakehouse-catalog", "psql", "-U", "x", "-d", "other", "-Atc", "select 1")
        self.assertEqual(r.returncode, 2)
        self.assertIn("names 'lakehouse'", r.stderr)
        self.assertEqual(self.fake_calls(), [])

    def test_exec_psql_refuses_unknown_flags(self):
        r = self.docker("exec", "payer-legacy-db", "psql", "-f", "x.sql")
        self.assertEqual(r.returncode, 2)

    def test_exec_options_refused(self):
        self.assertEqual(self.docker("exec", "-it", "payer-legacy-db", "psql").returncode, 2)

    def test_stats_returns_no_samples(self):
        r = self.docker("stats", "--no-stream", "--format", "{{json .}}", "payer-legacy-db")
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_stats_without_container_names_returns_no_samples(self):
        # upstream v3.10.0's scale benchmark samples every container and keeps its own (Phase 12)
        r = self.docker("stats", "--no-stream", "--format", "{{json .}}")
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_compose_config_gives_the_project_name(self):
        r = self.docker("compose", "config", "--format", "json", PDR_COMPOSE_PROJECT="proj")
        self.assertEqual(json.loads(r.stdout), {"name": "proj"})

    def test_compose_rm_empties_both_databases(self):
        r = self.docker("compose", "rm", "--stop", "--force", "--volumes", "legacy-db", "lakehouse-catalog")
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.fake_calls()
        self.assertEqual([c["argv"][c["argv"].index("-d") + 1] for c in calls], [LEGACY, CATALOG])
        for c in calls:
            self.assertIn("pg_drop_replication_slot", c["argv"][-1])
            self.assertIn("DROP SCHEMA %I CASCADE", c["argv"][-1])

    def test_compose_up_initialises_an_empty_legacy_database(self):
        r = self.docker("compose", "up", "-d", "--build", "--wait", "legacy-db", "lakehouse-catalog")
        self.assertEqual(r.returncode, 0, r.stderr)
        files = [c["argv"][-1] for c in self.fake_calls() if "-f" in c["argv"]]
        self.assertEqual(files, [str(self.dir / "legacy_db" / "init" / "01_schema.sql")])

    def test_compose_up_leaves_an_initialised_database(self):
        r = self.docker("compose", "up", "-d", "--wait", "legacy-db", FAKE_TABLES="12")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse([c for c in self.fake_calls() if "-f" in c["argv"]])

    def test_compose_refuses_other_verbs_and_flags(self):
        self.assertEqual(self.docker("compose", "down").returncode, 2)
        self.assertEqual(self.docker("compose", "rm", "--all", "legacy-db").returncode, 2)

    def test_volume_rm_is_a_no_op(self):
        r = self.docker("volume", "rm", "--force", "p_legacy_data")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.fake_calls(), [])

    def test_service_control_needs_a_backend(self):
        r = self.docker("stop", "payer-fhir-gateway")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no services backend", r.stderr)
        r = self.docker("exec", "payer-quality-dashboard", "python", "-c", "print(1)")
        self.assertEqual(r.returncode, 2)

    def test_service_control_through_local_engine(self):
        r = self.docker("restart", "payer-fhir-gateway-expiry", PDR_SERVICES_BACKEND="docker")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.fake_calls(), [{"prog": "docker", "argv": ["restart", "payer-fhir-gateway-expiry"]}])

    # --- upstream v3.8.0 / v3.9.0 API checks (A-57, D-68) -------------------------------

    def test_log_check_and_restarts_pass_to_the_local_engine(self):
        calls = [["ps", "--format", "{{.Names}}", "--filter", "name=payer-"],
                 ["logs", "payer-fhir-auth"],
                 ["restart", "payer-fhir-auth"],
                 ["restart", "payer-fhir-server", "payer-fhir-server-provider"],
                 ["exec", "payer-fhir-auth", "python", "-I", "/opt/auth/server.py", "--rotate-key"]]
        for args in calls:
            r = self.docker(*args, PDR_SERVICES_BACKEND="docker")
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([c["argv"] for c in self.fake_calls()], calls)

    def test_other_ps_and_logs_forms_refused(self):
        for args in (["ps"], ["ps", "-a"], ["ps", "--format", "{{.Names}}"], ["logs", "-f", "payer-fhir-auth"],
                     ["logs", "payer-fhir-auth", "payer-fhir-server"], ["logs", "pdr-eq-legacy"]):
            with self.subTest(args=args):
                self.assertEqual(self.docker(*args, PDR_SERVICES_BACKEND="docker").returncode, 2)
        self.assertEqual(self.fake_calls(), [])

    def test_log_check_needs_a_backend(self):
        self.assertEqual(self.docker("ps", "--format", "{{.Names}}", "--filter", "name=payer-").returncode, 2)
        self.assertEqual(self.docker("logs", "payer-fhir-auth").returncode, 2)

    def test_ecs_control_maps_only_the_rotation_exec(self):
        r = self.docker("exec", "payer-fhir-auth", "python", "-c", "print(1)", PDR_SERVICES_BACKEND="docker",
                        PDR_API_CONTROL="ecs:c/api")
        self.assertEqual(r.returncode, 2)
        self.assertIn("only the key rotation", r.stderr)
        self.assertEqual(self.fake_calls(), [])

    # --- upstream v3.7.0 failure check (item 9.4; A-48, D-64) ------------------------

    def test_legacy_outage_needs_a_control(self):
        r = self.docker("stop", "payer-legacy-db", PDR_SERVICES_BACKEND="docker")
        self.assertEqual(r.returncode, 2)
        self.assertIn("PDR_LEGACY_DB_CONTROL", r.stderr)
        self.assertEqual(self.fake_calls(), [])

    def test_legacy_outage_stops_and_starts_the_container_playing_rds(self):
        for verb in ("stop", "start"):
            r = self.docker(verb, "payer-legacy-db", PDR_LEGACY_DB_CONTROL="docker:pdr-eq-legacy")
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.fake_calls(), [{"prog": "docker", "argv": ["stop", "pdr-eq-legacy"]},
                                             {"prog": "docker", "argv": ["start", "pdr-eq-legacy"]}])

    def test_legacy_outage_only_stop_and_start_of_the_legacy_database(self):
        r = self.docker("restart", "payer-legacy-db", PDR_LEGACY_DB_CONTROL="docker:pdr-eq-legacy")
        self.assertEqual(r.returncode, 2)  # not upstream's call: goes to the (absent) services backend
        r = self.docker("stop", "payer-lakehouse-catalog", PDR_LEGACY_DB_CONTROL="docker:pdr-eq-legacy")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.fake_calls(), [])

    def test_gateway_kill_and_start_go_to_the_services_backend(self):
        # v3.7.0 item 9.1: provider_api_check kills the gateway while an export runs, then starts it
        for verb in ("kill", "start"):
            r = self.docker(verb, "payer-fhir-gateway", PDR_SERVICES_BACKEND="docker")
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([c["argv"] for c in self.fake_calls()],
                         [["kill", "payer-fhir-gateway"], ["start", "payer-fhir-gateway"]])

    def test_kill_refused_with_options_or_without_a_backend(self):
        self.assertEqual(self.docker("kill", "--signal", "HUP", "payer-fhir-gateway",
                                     PDR_SERVICES_BACKEND="docker").returncode, 2)
        self.assertEqual(self.docker("kill", "payer-fhir-gateway").returncode, 2)
        self.assertEqual(self.fake_calls(), [])

    def test_fhir_server_outage_calls_pass_through_the_local_engine(self):
        calls = [["inspect", "--format", "{{json .NetworkSettings.Networks}}", "payer-fhir-server-provider"],
                 ["network", "disconnect", "payer_default", "payer-fhir-server-provider"],
                 ["network", "connect", "--alias", "fhir-server-provider", "payer_default", "payer-fhir-server-provider"]]
        for args in calls:
            r = self.docker(*args, PDR_SERVICES_BACKEND="docker")
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([c["argv"] for c in self.fake_calls()], calls)

    def test_fhir_server_outage_needs_a_backend(self):
        r = self.docker("network", "disconnect", "payer_default", "payer-fhir-server-provider")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no services backend", r.stderr)

    def test_other_inspect_and_network_calls_refused(self):
        for args in (["inspect", "payer-fhir-server-provider"],
                     ["inspect", "--format", "{{json .NetworkSettings.Networks}}", "payer-fhir-gateway"],
                     ["network", "disconnect", "payer_default", "payer-fhir-gateway"],
                     ["network", "disconnect", "-f", "payer_default", "payer-fhir-server-provider"],
                     ["network", "connect", "payer_default", "payer-fhir-server-provider"],
                     ["network", "connect", "--alias", "other", "payer_default", "payer-fhir-server-provider"],
                     ["network", "rm", "payer_default"], ["network", "ls"]):
            r = self.docker(*args, PDR_SERVICES_BACKEND="docker")
            self.assertEqual(r.returncode, 2, args)
        self.assertEqual(self.fake_calls(), [])

    def test_fhir_server_outage_through_the_proxy(self):
        import time

        from pdr_adapters import outage_proxy
        sock = self.dir / "outage" / "control.sock"
        proxy = subprocess.Popen([sys.executable, "-I", str(ROOT / "adapters" / "pdr_adapters" / "outage_proxy.py"),
                                  "--listen", "127.0.0.1:0", "--upstream", "127.0.0.1:9", "--control", str(sock)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proxy.wait, 10)
        self.addCleanup(proxy.terminate)
        for _ in range(500):
            if sock.exists():
                break
            time.sleep(0.01)
        env = {"PDR_FHIR_OUTAGE_CONTROL": f"proxy:{sock}", "PDR_SERVICES_BACKEND": "docker"}
        r = self.docker("inspect", "--format", "{{json .NetworkSettings.Networks}}", "payer-fhir-server-provider", **env)
        self.assertEqual((r.returncode, json.loads(r.stdout)), (0, {"pdr-outage-proxy": {}}), r.stderr)
        r = self.docker("network", "disconnect", "pdr-outage-proxy", "payer-fhir-server-provider", **env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(outage_proxy.command(str(sock), "status")["state"], "cut")
        r = self.docker("network", "connect", "--alias", "fhir-server-provider", "pdr-outage-proxy",
                        "payer-fhir-server-provider", **env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(outage_proxy.command(str(sock), "status")["state"], "open")
        r = self.docker("network", "disconnect", "payer_default", "payer-fhir-server-provider", **env)
        self.assertEqual(r.returncode, 2)  # only the placeholder network the proxy named
        self.assertEqual(self.fake_calls(), [])  # never the Docker engine: HAPI untouched

    def test_proxy_unreachable_is_a_failure(self):
        r = self.docker("network", "disconnect", "pdr-outage-proxy", "payer-fhir-server-provider",
                        PDR_FHIR_OUTAGE_CONTROL=f"proxy:{self.dir / 'none.sock'}")
        self.assertEqual(r.returncode, 1)
        self.assertIn("outage proxy cut", r.stderr)

    def test_unknown_subcommands_refused(self):
        for args in (["ps"], ["run", "x"], ["image", "rm", "x"], []):
            self.assertEqual(self.docker(*args).returncode, 2, args)

    def test_unknown_platform_refused(self):
        self.assertEqual(self.docker("ps", platform="gcp").returncode, 2)


class HelpersTest(unittest.TestCase):
    def test_dsn_dbname(self):
        self.assertEqual(dsn_dbname(LEGACY), "payer_legacy")
        self.assertEqual(dsn_dbname("postgresql://u:p@h:5432/lakehouse?sslmode=require"), "lakehouse")
        self.assertIsNone(dsn_dbname("host=h user=u"))

    def test_redact(self):
        self.assertNotIn("s3cret", redact_dsn(LEGACY))
        self.assertNotIn("pw", redact_dsn("postgresql://u:pw@h/db"))

    def test_clear_data_path(self):
        self.assertEqual(reset.clear_data_path("/tmp/x"), 0)
        for bad in ("s3://bucket", "s3://bucket/", "gs://b/p"):
            with self.assertRaises(ConfigError):
                reset.clear_data_path(bad)


if __name__ == "__main__":
    unittest.main()
