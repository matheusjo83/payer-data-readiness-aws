"""On AWS, pdr-step refuses the emulator settings that would send S3 credentials over plain HTTP."""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import ClassVar
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "adapters"))

from pdr_adapters import step
from pdr_adapters.common import CONFIG_ERROR


class PlainHttpTest(unittest.TestCase):
    def test_reasons(self):
        f = step.plain_http_settings
        self.assertEqual(f("aws", {}), "")
        self.assertEqual(f("aws", {"DBT_TARGET": "s3"}), "")
        self.assertIn("LAKEHOUSE_S3_ENDPOINT", f("aws", {"LAKEHOUSE_S3_ENDPOINT": "h:9000"}))
        self.assertIn("s3_emulator", f("aws", {"DBT_TARGET": "s3_emulator"}))
        self.assertEqual(f("local", {"LAKEHOUSE_S3_ENDPOINT": "127.0.0.1:9000", "DBT_TARGET": "s3_emulator"}), "")

    def test_run_refuses_before_any_work(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "Makefile").write_text("all:\n")
            env = {"PDR_PLATFORM": "aws", "PDR_UPSTREAM_DIR": d, "PDR_RESULTS_DIR": d + "/r",
                   "LAKEHOUSE_S3_ENDPOINT": "h:9000"}
            with mock.patch.dict(os.environ, env), mock.patch.object(step.inputs, "materialize") as m, \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                code = step.run("load-fhir", [])
            self.assertEqual(code, CONFIG_ERROR)
            self.assertIn("plain HTTP", err.getvalue())
            m.assert_not_called()


class LoopbackEmulatorTest(unittest.TestCase):
    """The equivalence matrix runs the aws paths against a local emulator. The guard of 2026-12-12
    refused it, and the adapted side failed on every tag from rc.1 to rc.4 (0.8-98)."""

    def bootstrap_env(self) -> dict:
        """What tools/equivalence/bootstrap.sh gives the adapted side, read from the script."""
        text = (Path(__file__).resolve().parents[1] / "tools/equivalence/bootstrap.sh").read_text()
        env = {}
        for line in text.splitlines():
            if line.startswith("emit "):
                k, v = line[5:].split(" ", 1)
                env[k] = v.strip('"').replace("$S3_PORT", "5555")
        self.assertIn('for k in ACCESS_KEY_ID SECRET_ACCESS_KEY; do emit "AWS_$k" test; done', text)
        return {**env, "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}

    def test_the_matrix_environment_passes(self):
        env = self.bootstrap_env()
        self.assertEqual((env["PDR_PLATFORM"], env["DBT_TARGET"], env["LAKEHOUSE_S3_ENDPOINT"]),
                         ("aws", "s3_emulator", "127.0.0.1:5555"))
        self.assertEqual(step.plain_http_settings("aws", env), "")

    # What Fargate gives every task (tools/contract/run.py sets the same): any one of them is enough.
    ECS: ClassVar[dict] = {"AWS_CONTAINER_CREDENTIALS_RELATIVE_URI": "/v2/credentials/x", "ECS_CONTAINER_METADATA_URI_V4": "http://x/v4/y",
           "AWS_EXECUTION_ENV": "AWS_ECS_FARGATE"}

    def test_refused_in_an_aws_task_by_each_sign_alone(self):
        base = self.bootstrap_env()
        for k, v in self.ECS.items():
            self.assertIn("never set on aws", step.plain_http_settings("aws", {**base, k: v}), k)

    def test_refused_with_any_real_credential(self):
        base = self.bootstrap_env()
        for k in ("AWS_CONTAINER_CREDENTIALS_FULL_URI", "ECS_CONTAINER_METADATA_URI", "AWS_WEB_IDENTITY_TOKEN_FILE",
                  "AWS_ROLE_ARN", "AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SHARED_CREDENTIALS_FILE", "AWS_CONFIG_FILE",
                  "AWS_SESSION_TOKEN", "AWS_SECURITY_TOKEN", "aws_session_token"):
            self.assertNotEqual(step.plain_http_settings("aws", {**base, k: "x"}), "", k)
        for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
            for v in ("a-real-key", "test2", "TEST", " test", ""):
                self.assertNotEqual(step.plain_http_settings("aws", {**base, k: v}), "", (k, v))
            self.assertNotEqual(step.plain_http_settings("aws", {n: v for n, v in base.items() if n != k}), "", k)

    def test_refused_for_any_endpoint_that_is_not_the_loopback_address(self):
        base = self.bootstrap_env()
        for v in ("10.0.0.5:9000", "169.254.170.2:80", "0.0.0.0:9000", "s3.example.com:80", "localhost:9000",
                  "127.0.0.1.example.com:80", "127.0.0.1:80@example.com", "example.com/127.0.0.1:80", "127.0.0.1",
                  "http://127.0.0.1:9000", "127.0.0.1:9000/x", "127.0.0.1:9000\n", "127x0x0x1:9000", "127.0.0.1:\u0669", ""):
            self.assertNotEqual(step.plain_http_settings("aws", {**base, "LAKEHOUSE_S3_ENDPOINT": v}), "", repr(v))
        for k in ("AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_S3"):  # refused before the exception is considered
            self.assertIn("custom AWS endpoint", step.plain_http_settings("aws", {**base, k: "http://127.0.0.1:1"}), k)

    def run_step(self, extra: dict) -> tuple[int, str, bool]:
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "Makefile").write_text("all:\n")
            env = {**self.bootstrap_env(), "PDR_UPSTREAM_DIR": d, "PDR_RESULTS_DIR": d + "/r", **extra}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(step.inputs, "materialize") as m, \
                    mock.patch.object(step.inputs, "required", return_value="past the guard"), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                return step.run("load-fhir", []), err.getvalue(), m.called

    def test_the_whole_step_stops_before_any_work_in_an_aws_task(self):
        code, err, _ = self.run_step({})
        self.assertIn("past the guard", err, "the matrix goes on")
        code, err, worked = self.run_step(self.ECS)
        self.assertEqual((code, worked), (CONFIG_ERROR, False))
        self.assertIn("plain HTTP", err)
        self.assertNotIn("past the guard", err)


class OtherHttpPathsTest(unittest.TestCase):
    """D-88 TLS follow-up: botocore's endpoint overrides, and the local emulator kept working."""

    def test_aws_endpoint_overrides_refused_on_aws_only(self):
        f = step.plain_http_settings
        for k in ("AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_S3", "aws_endpoint_url_sts"):
            self.assertIn("custom AWS endpoint", f("aws", {k: "http://h:9000"}), k)
            self.assertEqual(f("local", {k: "http://127.0.0.1:9000"}), "", k)
        self.assertEqual(f("aws", {"AWS_ENDPOINT_URL": ""}), "")

    def test_local_emulator_settings_pass_the_guard(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "Makefile").write_text("all:\n")
            env = {"PDR_PLATFORM": "local", "PDR_UPSTREAM_DIR": d, "PDR_RESULTS_DIR": d + "/r",
                   "LAKEHOUSE_S3_ENDPOINT": "127.0.0.1:9000", "DBT_TARGET": "s3_emulator",
                   "AWS_ENDPOINT_URL": "http://127.0.0.1:9000"}
            with mock.patch.dict(os.environ, env), mock.patch.object(step.inputs, "materialize", return_value=[]) as m, \
                    mock.patch.object(step, "precondition", return_value="stop here"), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                step.run("load-fhir", [])
            self.assertNotIn("plain HTTP", err.getvalue())
            self.assertIn("stop here", err.getvalue(), "the run went past the guard")
            m.assert_not_called()


class EndpointsModuleTest(unittest.TestCase):
    def test_refusal_and_campaign_refuses_before_any_session(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from tools.lifecycle import campaign, endpoints
        self.assertEqual(endpoints.refusal({}), "")
        self.assertIn("AWS_ENDPOINT_URL_S3", endpoints.refusal({"AWS_ENDPOINT_URL_S3": "http://x"}))
        with mock.patch.dict(os.environ, {"AWS_ENDPOINT_URL": "http://h:1"}), \
                mock.patch.dict(sys.modules, {"boto3": None}), redirect_stdout(io.StringIO()) as out:
            code = campaign.main(["smoke", "--campaign", "C1-smoke", "--deployment-id", "smoke-12122300-ab12cd34",
                                  "--out", tempfile.mkdtemp()])
        self.assertEqual(code, campaign.EXIT["refused"])
        self.assertIn("custom AWS endpoint", out.getvalue())


if __name__ == "__main__":
    unittest.main()
