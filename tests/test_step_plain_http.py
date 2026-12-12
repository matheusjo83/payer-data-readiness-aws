"""On AWS, pdr-step refuses the emulator settings that would send S3 credentials over plain HTTP."""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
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
