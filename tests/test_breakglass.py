"""The break-glass wrapper (D-80; document 24): authorization record, operator identity, lease,
intent before the command, timeout, interruption on ownership loss, suspension, cancellation and
the audit record. Standard library only: the lease runs on the in-memory store of test_lease.py,
the commands are local Python one-liners. Never AWS.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))
sys.path.insert(0, str(ROOT / "tools" / "lifecycle"))
sys.path.insert(0, str(ROOT / "tests"))

import breakglass as B
from pdr_lifecycle import lease as L
from test_lease import MemoryStore

ACCOUNT = "1" * 12  # the documented placeholder account
DEP = "c1-smoke-1211"
OWNER = {"Account": ACCOUNT, "Arn": "arn:aws:sts::111111111111:assumed-role/pdr-breakglass/owner-session"}
PY = sys.executable


def now():
    return dt.datetime.now(dt.UTC)


class BreakGlassCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = MemoryStore()
        self.marker = self.tmp / "ran"
        self.cancel = threading.Event()

    def auth(self, **over):
        rec = {"schema": 1, "id": "BG-20261211-01", "approved_by": "owner", "operator": "pdr-breakglass",
               "deployment_id": DEP, "reason": "campaign lease stuck after a lost runner",
               "not_before": (now() - dt.timedelta(minutes=5)).isoformat(),
               "expires_at": (now() + dt.timedelta(hours=2)).isoformat(),
               "max_runtime_s": 1800, "commands": [[PY, "-c"]]}
        rec.update(over)
        p = self.tmp / "auth.json"
        p.write_text(json.dumps(rec))
        return p

    def args(self, code="import pathlib,sys; pathlib.Path(sys.argv[1]).write_text('x')", timeout=60, auth=None,
             command=None):
        return argparse.Namespace(deployment_id=DEP, authorization=str(auth or self.auth()), timeout=timeout,
                                  state_bucket="pdr-tfstate-sim", out=str(self.tmp / "out"),
                                  command=command or [PY, "-c", code, str(self.marker)])

    def run_bg(self, args=None, identity=OWNER, **kw):
        kw.setdefault("heartbeat_s", 0.2)
        kw.setdefault("grace_s", 1)
        kw.setdefault("kill_after_s", 1)
        kw.setdefault("watch_poll_s", 0.1)
        return B.run(args or self.args(), store=self.store, identity=identity, cancel=self.cancel, **kw)

    def record(self):
        return L.read(self.store, DEP)

    def other(self, kind="campaign", max_runtime_s=9000, ttl_s=1800, clock=None):
        lease = L.Lease(self.store, DEP, L.Holder(kind, "run-9", max_runtime_s), ttl_s, 60,
                        clock=clock or L.utcnow)
        lease.acquire()
        return lease


class AuthorizationTest(BreakGlassCase):
    def assertRefused(self, audit, text):
        self.assertEqual(audit["result"], "refused")
        self.assertIn(text, audit["reason"])
        self.assertFalse(self.marker.exists(), "the command ran")
        self.assertEqual(self.store.writes, [], "the lease was written")

    def test_refusals(self):
        cases = [
            ({"id": "x"}, "invalid ID"),
            ({"schema": 2}, "another schema"),
            ({"reason": " "}, "a reason"),
            ({"deployment_id": "other-dep"}, "another deployment"),
            ({"expires_at": (now() - dt.timedelta(minutes=1)).isoformat()}, "not valid now"),
            ({"expires_at": (now() - dt.timedelta(minutes=10)).isoformat()}, "window"),
            ({"not_before": (now() + dt.timedelta(minutes=1)).isoformat()}, "not valid now"),
            ({"not_before": (now() - dt.timedelta(hours=23)).isoformat(),
              "expires_at": (now() + dt.timedelta(hours=2)).isoformat()}, "at most 24 h"),
            ({"not_before": "2026-12-11T10:00:00"}, "times are invalid"),
            ({"max_runtime_s": 30}, "timeout"),
            ({"commands": [["terraform", "destroy"]]}, "not one the authorization record allows"),
            ({"commands": []}, "lists no command"),
            ({"operator": "someone-else"}, "not the operator"),
        ]
        for over, text in cases:
            with self.subTest(over=over):
                self.assertRefused(self.run_bg(self.args(auth=self.auth(**over))), text)

    def test_missing_fields_and_not_json(self):
        p = self.tmp / "bad.json"
        p.write_text(json.dumps({"schema": 1}))
        self.assertRefused(self.run_bg(self.args(auth=p)), "lacks")
        p.write_text("{")
        self.assertRefused(self.run_bg(self.args(auth=p)), "not JSON")

    def test_timeout_above_the_hard_limit(self):
        self.assertRefused(self.run_bg(self.args(auth=self.auth(max_runtime_s=99999), timeout=3601)), "timeout")

    def test_campaign_and_watchdog_roles_never_break_glass(self):
        for role in ("pdr-github-cleanup", "pdr-github-deploy", "pdr-watchdog"):
            ident = {"Account": ACCOUNT, "Arn": f"arn:aws:sts::111111111111:assumed-role/{role}/s"}
            self.assertRefused(self.run_bg(self.args(auth=self.auth(operator=role)), identity=ident),
                               "never runs break-glass")

    def test_unknown_principal(self):
        self.assertRefused(self.run_bg(identity={"Arn": "arn:aws:iam::111111111111:root"}), "neither")

    def test_iam_user_operator(self):
        ident = {"Account": ACCOUNT, "Arn": "arn:aws:iam::111111111111:user/ops/owner"}
        audit = self.run_bg(self.args(auth=self.auth(operator="owner")), identity=ident)
        self.assertEqual(audit["result"], "success")


class LeaseTest(BreakGlassCase):
    def test_runs_under_the_lease_with_an_intent_first(self):
        audit = self.run_bg()
        self.assertEqual((audit["result"], audit["exit"]), ("success", 0))
        self.assertTrue(self.marker.exists())
        rec = self.record()
        self.assertEqual(rec["status"], "released")
        self.assertEqual(rec["holder"]["kind"], "breakglass")
        self.assertEqual(rec["holder"]["max_runtime_s"], 60 + B.MARGIN_S)
        self.assertIn("not audited", rec["outcome"])
        events = [h["event"] for h in rec["history"]]
        self.assertEqual(events[0], "acquired")
        self.assertLess(events.index("intent"), events.index("released"))
        self.assertIn("BG-20261211-01", rec["holder"]["run_id"])

    def test_the_audit_record(self):
        self.run_bg()
        text = (self.tmp / "out" / "breakglass-audit.json").read_text()
        audit = json.loads(text)
        self.assertEqual((audit["operator"], audit["session"]), ("pdr-breakglass", "owner-session"))
        self.assertEqual(audit["authorization"]["id"], "BG-20261211-01")
        self.assertEqual(len(audit["authorization"]["sha256"]), 64)
        self.assertNotIn(ACCOUNT, text)
        self.assertNotIn("arn:", text)
        self.assertIn("never a clean result", audit["note"])

    def test_a_valid_lease_of_any_holder_refuses(self):
        for kind, max_rt, ttl in (("campaign", 9000, 1800), ("cleanup", 3600, 600), ("watchdog", 120, 300)):
            with self.subTest(kind=kind):
                self.store = MemoryStore()
                self.other(kind, max_rt, ttl)
                before = self.record()
                audit = self.run_bg()
                self.assertEqual(audit["result"], "refused")
                self.assertIn("the lease is held", audit["reason"])
                self.assertFalse(self.marker.exists())
                self.assertEqual(self.record(), before)

    def test_takeover_only_on_the_runtime_proof(self):
        past = now() - dt.timedelta(hours=1)
        self.other("campaign", 9000, 1800, clock=lambda: past)  # expired, 9000 s bound not passed
        self.assertEqual(self.run_bg()["result"], "refused")
        self.store = MemoryStore()
        older = now() - dt.timedelta(hours=3)
        self.other("campaign", 3600, 1800, clock=lambda: older)  # expired and bound passed
        audit = self.run_bg()
        self.assertEqual(audit["result"], "success")
        self.assertIn("takeover from campaign (runtime bound elapsed)", audit["lease"][0])

    def test_unreadable_lease_refuses(self):
        self.store.read_fails = True
        audit = self.run_bg()
        self.assertEqual(audit["result"], "refused")
        self.assertFalse(self.marker.exists())


class InterruptionTest(BreakGlassCase):
    # The slow command writes the marker when it starts, so a test acts during the command, never on
    # a fixed timer that a loaded machine can fire before the command runs.
    SLOW = "import pathlib,sys,time; pathlib.Path(sys.argv[1]).write_text('x'); time.sleep(30)"

    def when_started(self, action, timeout_s=30.0):
        def wait():
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                if self.marker.exists():
                    action()
                    return
                time.sleep(0.02)
        threading.Thread(target=wait, daemon=True).start()

    def test_timeout(self):
        t0 = time.monotonic()
        audit = self.run_bg(self.args(code=self.SLOW, timeout=1))
        self.assertLess(time.monotonic() - t0, 15)
        self.assertEqual((audit["result"], audit["reason"]), ("interrupted", "deadline"))
        self.assertEqual(audit["signals"][0], "SIGINT")
        self.assertEqual(self.record()["status"], "released")

    def test_lease_loss_interrupts_the_command(self):
        def steal():
            key = L.key_for(DEP)
            body, _ = self.store.objects[key]
            rec = json.loads(body)
            rec["holder"] = {"kind": "cleanup", "owner_id": "x", "run_id": "run-c", "max_runtime_s": 3600}
            self.store.objects[key] = (json.dumps(rec).encode(), '"stolen"')
        self.when_started(steal)
        audit = self.run_bg(self.args(code=self.SLOW))
        self.assertEqual((audit["result"], audit["reason"]), ("interrupted", "lease lost"))
        self.assertTrue(any(e.startswith("lost:") for e in audit["lease"]))
        self.assertEqual(json.loads(self.store.objects[L.key_for(DEP)][0])["holder"]["kind"], "cleanup")  # untouched

    def test_cancellation(self):
        self.when_started(self.cancel.set)
        audit = self.run_bg(self.args(code=self.SLOW))
        self.assertEqual(audit["result"], "cancelled")
        self.assertEqual(B.EXIT[audit["result"]], 130)
        self.assertEqual(self.record()["status"], "released")

    def test_the_command_dies_with_the_wrapper(self):
        """A wrapper killed with SIGKILL (no cleanup at all) takes the command with it (Linux)."""
        if not sys.platform.startswith("linux"):
            self.skipTest("PR_SET_PDEATHSIG is Linux only")
        import os
        import signal
        import subprocess
        pidfile, child_py, wrapper_py = self.tmp / "child.pid", self.tmp / "child.py", self.tmp / "wrapper.py"
        child_py.write_text(f"import os, pathlib, time\npathlib.Path({str(pidfile)!r}).write_text(str(os.getpid()))\n"
                            "time.sleep(60)\n")
        wrapper_py.write_text(f"import subprocess, sys\nsys.path.insert(0, {str(ROOT / 'tools' / 'lifecycle')!r})\n"
                              f"import breakglass as B\nsubprocess.run(B.launched([sys.executable, {str(child_py)!r}]))\n")
        code = wrapper_py.read_text()
        wrapper = subprocess.Popen([PY, "-c", code])
        for _ in range(100):
            if pidfile.exists() and pidfile.read_text():
                break
            time.sleep(0.05)
        child = int(pidfile.read_text())
        wrapper.send_signal(signal.SIGKILL)
        wrapper.wait()
        for _ in range(100):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            os.kill(child, signal.SIGKILL)
            self.fail("the command outlived the wrapper")

    def test_the_launcher_refuses_an_orphan(self):
        import subprocess
        r = subprocess.run(B.launched([PY, "-c", "print('ran')"])[:3] + ["1", PY, "-c", "print('ran')"],
                           capture_output=True, text=True)
        self.assertNotIn("ran", r.stdout)
        self.assertIn("the wrapper is gone", r.stderr)

    def test_intent_failure_means_no_command(self):
        real = L.Lease.intent

        def intent(lease, op, **kw):
            self.store.fail_next = 1
            return real(lease, op, **kw)
        with mock.patch.object(L.Lease, "intent", intent), mock.patch.object(L.Lease, "remaining", return_value=0.0):
            audit = self.run_bg()
        self.assertEqual(audit["result"], "interrupted")
        self.assertFalse(self.marker.exists())


class SuspendWatcherTest(unittest.TestCase):
    def setUp(self):
        self.t = {"boot": 0.0, "mono": 0.0, "wall": 0.0}
        self.lease = mock.Mock()
        self.lost = []
        self.w = B.SuspendWatcher(self.lease, self.lost.append, boot=lambda: self.t["boot"],
                                  mono=lambda: self.t["mono"], wall=lambda: self.t["wall"])

    def step(self, boot, mono, wall):
        last = (self.t["boot"], self.t["mono"], self.t["wall"])
        self.t.update(boot=self.t["boot"] + boot, mono=self.t["mono"] + mono, wall=self.t["wall"] + wall)
        return self.w.check(last)

    def test_no_suspension(self):
        self.step(1, 1, 1)
        self.lease.renew.assert_not_called()
        self.assertEqual(self.w.suspensions, [])

    def test_boot_clock_jump_renews_at_once(self):
        self.step(600, 1, 600)
        self.lease.renew.assert_called_once()
        self.assertEqual(self.w.suspensions[0]["lease"], "renewed after resume")
        self.assertEqual(self.lost, [])

    def test_wall_clock_jump_alone_is_detected(self):
        self.step(1, 1, 600)  # a platform without CLOCK_BOOTTIME
        self.lease.renew.assert_called_once()

    def test_lease_lost_after_resume_interrupts(self):
        self.lease.renew.side_effect = L.LeaseLost("lease changed under this holder")
        self.step(900, 1, 900)
        self.assertEqual(len(self.lost), 1)
        self.assertIn("suspended for", self.lost[0])
        self.assertIn("lost after resume", self.w.suspensions[0]["lease"])

    def test_the_lease_clock_counts_suspension(self):
        clk = getattr(time, "CLOCK_BOOTTIME", None)
        if clk is None:
            self.skipTest("no CLOCK_BOOTTIME on this platform")
        self.assertAlmostEqual(B.boottime(), time.clock_gettime(clk), delta=1.0)


if __name__ == "__main__":
    unittest.main()
