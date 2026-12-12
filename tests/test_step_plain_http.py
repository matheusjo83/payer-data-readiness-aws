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


if __name__ == "__main__":
    unittest.main()
