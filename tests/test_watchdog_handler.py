"""Watchdog code (D-42), standard library only: no AWS SDK at import, dry run unless the mode is
exactly "act", nothing selected without a registry. The selection rule itself is tested
against the fake cloud in test_lifecycle.py."""

from __future__ import annotations

import ast
import datetime as dt
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))
from pdr_lifecycle import inventory, watchdog
from pdr_lifecycle.tags import PROJECT, Deployment, Registry

NOW = dt.datetime(2026, 12, 8, 12, tzinfo=dt.UTC)
EXPIRED = {"pdr:project": PROJECT, "pdr:deployment-id": "d-1", "pdr:expires-at": "2026-12-08T11:00:00Z"}


class WatchdogHandlerTest(unittest.TestCase):
    def test_no_aws_sdk_at_module_level(self):
        for f in (ROOT / "lifecycle/pdr_lifecycle").glob("*.py"):
            tree = ast.parse(f.read_text())
            top = {a.name.split(".")[0] for n in tree.body if isinstance(n, ast.Import) for a in n.names}
            top |= {(n.module or "").split(".")[0] for n in tree.body if isinstance(n, ast.ImportFrom)}
            self.assertFalse(top & {"boto3", "botocore", "moto"}, f.name)

    def test_only_act_acts(self):
        sys.path.insert(0, str(ROOT / "tests"))
        from test_lease import MemoryStore
        started = NOW - dt.timedelta(hours=2)
        res = [inventory.Resource("ecs", "task", "t1", EXPIRED, "RUNNING", started, attrs={"cluster": "c"})]
        reg = Registry([Deployment("d-1", "us-east-1", "pdr-x", NOW)])
        store = MemoryStore()
        with mock.patch.object(inventory, "collect", return_value=inventory.Inventory(res)), \
                mock.patch.object(watchdog, "default_vpcs", return_value=set()), \
                mock.patch.object(watchdog, "running_executions", return_value=[]), \
                mock.patch.object(watchdog, "act") as act:
            for mode in ("dry-run", "ACT", "act ", "", "yes"):
                plan = watchdog.run(None, reg, NOW, mode, store=store)
                self.assertEqual((plan.mode, len(plan.selected), plan.done), ("dry-run", 1, []), mode)
            act.assert_not_called()
            plan = watchdog.run(None, reg, NOW, "act", store=store)
            self.assertEqual(act.call_count, 1)
            self.assertEqual(len(plan.done), 1)
            act.reset_mock()
            plan = watchdog.run(None, reg, NOW, "act")  # no lease store: never acts
            act.assert_not_called()

    def test_handler_without_registry_selects_nothing(self):
        with mock.patch.dict(os.environ, {"PDR_WATCHDOG_MODE": "act"}, clear=False):
            os.environ.pop("PDR_REGISTRY_URI", None)
            out = watchdog.handler({}, None)
        self.assertEqual(out["mode"], "dry-run")
        self.assertIn("no registry", out["error"])


if __name__ == "__main__":
    unittest.main()
