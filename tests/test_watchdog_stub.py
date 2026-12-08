"""The v0.2.0 watchdog stub must be inert: no AWS SDK, no actions."""

from __future__ import annotations

import ast
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HANDLER = ROOT / "infra" / "lambda" / "watchdog" / "handler.py"


class WatchdogStubTest(unittest.TestCase):
    def test_returns_no_actions(self):
        spec = importlib.util.spec_from_file_location("handler", HANDLER)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        result = mod.handler({}, None)
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["actions"], [])

    def test_imports_no_aws_sdk(self):
        tree = ast.parse(HANDLER.read_text())
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                 for a in (n.names if isinstance(n, ast.Import) else [ast.alias(n.module or "")])}
        self.assertFalse(names & {"boto3", "botocore", "aioboto3"}, names)


if __name__ == "__main__":
    unittest.main()
