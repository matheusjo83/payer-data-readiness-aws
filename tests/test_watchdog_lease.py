"""The watchdog's lease protocol and activity signals (A-72, A-73, D-79; document 21, section 10).
Standard library only: the inventory, the activity reads and the destructive calls are replaced,
the lease runs on the in-memory store of test_lease.py (S3's conditional-write behaviour, with
fault injection). Every negative test asserts zero destructive calls. Never AWS.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))
sys.path.insert(0, str(ROOT / "tests"))

from pdr_lifecycle import inventory, watchdog
from pdr_lifecycle import lease as L
from pdr_lifecycle.tags import PROJECT, Deployment, Registry
from test_lease import MemoryStore

T0 = dt.datetime(2026, 12, 11, 12, 0, tzinfo=dt.UTC)
DEP = "c1-smoke-1211"
PAST = T0 - dt.timedelta(hours=1)
OLD = T0 - dt.timedelta(hours=2)  # started long before the activity window
TAGS = {"pdr:project": PROJECT, "pdr:deployment-id": DEP, "pdr:expires-at": "2026-12-11T11:00:00Z"}


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t

    def mono(self):
        return (self.t - T0).total_seconds()

    def advance(self, s):
        self.t += dt.timedelta(seconds=s)


def task(i, started=OLD, state="RUNNING", tags=TAGS):
    return inventory.Resource("ecs", "task", f"arn:task/pdr-sim/t{i}", dict(tags), state, started, attrs={"cluster": "c"})


def endpoint(i, **attrs):
    # F-12: a legitimate endpoint sits in a VPC of the deployment and carries the registry's prefix
    attrs = {"vpc_id": "vpc-dep", **attrs}
    return inventory.Resource("ec2", "vpc-endpoint", f"vpce-{i}", {**TAGS, "Name": f"pdr-sim-x-ep{i}"}, "available",
                              attrs=attrs)


def vpc(vpc_id="vpc-dep"):
    return inventory.Resource("ec2", "vpc", vpc_id, {**TAGS, "Name": "pdr-sim-x-vpc"}, "available",
                              attrs={"is_default": False})


class WatchdogLeaseCase(unittest.TestCase):
    def setUp(self):
        self.store, self.clock = MemoryStore(), Clock()
        self.resources = [task(1), endpoint(1), endpoint(2), vpc()]
        self.executions: list | Exception = []
        self.inv_errors: dict = {}
        self.vpcs: set | Exception = {"vpc-default"}
        self.calls: list[str] = []
        self.on_act = None
        self.reg = Registry([Deployment(DEP, "us-east-1", "pdr-sim-x", PAST)])

        def collect(*a, **kw):
            return inventory.Inventory(list(self.resources), dict(self.inv_errors))

        def running(*a):
            if isinstance(self.executions, Exception):
                raise self.executions
            return list(self.executions)

        def vpcs(*a):
            if isinstance(self.vpcs, Exception):
                raise self.vpcs
            return set(self.vpcs)

        def act(session, region, r):
            self.calls.append(r.id)
            if self.on_act:
                self.on_act(r)
            r.state = "STOPPED" if r.kind == "task" else "deleting"  # as AWS reports it afterwards
        for target, new in ((inventory, {"collect": collect}),
                            (watchdog, {"running_executions": running, "default_vpcs": vpcs, "act": act})):
            for name, fn in new.items():
                p = mock.patch.object(target, name, fn)
                p.start()
                self.addCleanup(p.stop)

    def run_wd(self, mode="act", **kw):
        kw.setdefault("store", self.store)
        return watchdog.run(None, self.reg, self.clock(), mode, state_bucket="pdr-tfstate-sim", run_id="req-1",
                            clock=self.clock, monotonic=self.clock.mono, **kw)

    def other(self, kind, max_runtime_s, ttl_s=1800, run_id="run-9"):
        lease = L.Lease(self.store, DEP, L.Holder(kind, run_id, max_runtime_s), ttl_s, 300 if ttl_s > 300 else 60,
                        clock=self.clock, monotonic=self.clock.mono)
        lease.acquire()
        return lease

    def record(self):
        return L.read(self.store, DEP)

    def alerts(self, plan):
        return [a["alert"] for a in plan.alerts]


class PositiveTest(WatchdogLeaseCase):
    def test_1_absent_lease_acquired_acted_released(self):
        plan = self.run_wd()
        self.assertEqual(sorted(self.calls), ["arn:task/pdr-sim/t1", "vpce-1", "vpce-2"])
        rec = self.record()
        self.assertEqual((rec["status"], rec["outcome"]), ("released", "watchdog: 3 actions, 0 errors"))
        self.assertEqual(rec["holder"]["kind"], "watchdog")
        self.assertEqual(rec["holder"]["max_runtime_s"], 120)
        events = [h["event"] for h in rec["history"]]
        self.assertEqual(events[0], "acquired")
        self.assertEqual(events.count("intent"), 3)
        self.assertIn("released", plan.leases[DEP])

    def test_2_released_lease_needs_no_proof(self):
        self.other("campaign", 9000).release("clean")
        self.run_wd()
        self.assertEqual(len(self.calls), 3)
        self.assertIn("acquired after release", [h["event"] for h in self.record()["history"]])

    def test_3_takeover_only_after_the_campaign_runtime_bound(self):
        self.other("campaign", 3600, ttl_s=1800)
        self.clock.advance(3600 + 60 + 1)
        plan = self.run_wd()
        self.assertEqual(len(self.calls), 3)
        events = [h["event"] for h in self.record()["history"]]
        self.assertIn("takeover from campaign (runtime bound elapsed)", events)
        self.assertEqual(self.alerts(plan), [])

    def test_4_dry_run_writes_intents_and_calls_nothing(self):
        plan = self.run_wd("dry-run")
        self.assertEqual(self.calls, [])
        self.assertEqual((plan.calls, len(plan.would_act)), (0, 3))
        rec = self.record()
        self.assertEqual(rec["status"], "released")
        self.assertTrue(rec["outcome"].startswith("watchdog dry run: 3 would act"))
        for mode in ("ACT", "act ", "", "yes"):
            self.assertEqual(self.run_wd(mode).mode, "dry-run")
        self.assertEqual(self.calls, [])

    def test_nothing_expired_means_no_lease_write(self):
        self.resources = [task(1, tags={**TAGS, "pdr:expires-at": "2026-12-12T00:00:00Z"})]
        plan = self.run_wd()
        self.assertIsNone(self.record())
        self.assertEqual(self.store.writes, [])
        self.assertEqual(plan.not_expired, 1)


class NegativeTest(WatchdogLeaseCase):
    def assertNothing(self, plan, alert=None):
        self.assertEqual(self.calls, [])
        self.assertEqual(plan.done, [])
        if alert:
            self.assertIn(alert, self.alerts(plan))

    def test_5_expired_campaign_lease_within_its_runtime_bound(self):
        self.other("campaign", 9000, ttl_s=1800)
        self.clock.advance(1800 + 61)  # expired, but 9000 s not elapsed
        before = self.record()
        self.assertNothing(self.run_wd(), "stale-lease")
        self.assertEqual(self.record(), before)

    def test_6_valid_campaign_lease(self):
        self.other("campaign", 9000)
        self.assertNothing(self.run_wd(), "expired-but-held")

    def test_7_valid_cleanup_lease(self):
        self.other("cleanup", 3600, ttl_s=600)
        plan = self.run_wd()
        self.assertNothing(plan, "expired-but-held")
        self.assertIn("busy", plan.leases[DEP])

    def test_8_corrupt_lease_is_never_overwritten(self):
        self.store.objects[L.key_for(DEP)] = (b"{not json", '"e0"')
        self.assertNothing(self.run_wd(), "lease-corrupt")
        self.assertEqual(self.store.objects[L.key_for(DEP)], (b"{not json", '"e0"'))
        self.store.objects[L.key_for(DEP)] = (json.dumps({"schema": 1, "deployment_id": "other"}).encode(), '"e0"')
        self.assertNothing(self.run_wd(), "lease-corrupt")

    def test_9_a_listing_error_stops_the_deployment(self):
        self.inv_errors = {"rds": "AccessDenied"}
        plan = self.run_wd()
        self.assertNothing(plan, "read-failed")
        self.assertEqual(self.store.writes, [])
        self.assertIn(f"{DEP}/rds", plan.errors)

    def test_10_running_execution_blocks(self):
        self.executions = ["arn:execution:1"]
        plan = self.run_wd()
        self.assertNothing(plan, "expired-but-active")
        self.assertEqual(self.store.writes, [])

    def test_10_unreadable_step_functions_blocks(self):
        self.executions = RuntimeError("AccessDenied: states:ListExecutions")
        self.assertNothing(self.run_wd(), "read-failed")

    def test_10_recent_or_starting_or_undated_task_blocks(self):
        for t in (task(2, started=T0 - dt.timedelta(minutes=5)), task(3, state="PROVISIONING"), task(4, started=None),
                  task(5, started=T0 + dt.timedelta(minutes=1))):
            self.resources = [task(1), t]
            self.assertNothing(self.run_wd(), "expired-but-active")

    def test_10_the_ecs_window_is_configurable_within_bounds(self):
        self.resources = [task(1), task(2, started=T0 - dt.timedelta(minutes=10))]
        self.assertNothing(self.run_wd(window_s=900), "expired-but-active")
        self.run_wd(window_s=300)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(watchdog.ecs_window({}), 900)
        self.assertEqual(watchdog.ecs_window({"PDR_WATCHDOG_ECS_WINDOW_S": "1200"}), 1200)
        for bad in ("299", "3601", "15m", "-1"):
            with self.assertRaises(watchdog.ConfigError):
                watchdog.ecs_window({"PDR_WATCHDOG_ECS_WINDOW_S": bad})

    def test_10_unknown_default_vpcs_block(self):
        self.vpcs = RuntimeError("throttled")
        self.assertNothing(self.run_wd(), "read-failed")

    def test_11_protected_resources_are_never_selected(self):
        self.resources = [endpoint(1, vpc_id="vpc-default"), task(2, tags={**TAGS, "pdr:lifecycle": "permanent"}),
                          inventory.Resource("ecs", "task", "arn:task/t9", dict(TAGS), "RUNNING", OLD,
                                             attrs={"cluster": "arn:cluster/pdr-guardrails-ops"})]
        plan = self.run_wd()
        self.assertNothing(plan)
        self.assertEqual(len(plan.protected), 3)
        self.assertEqual(self.store.writes, [])

    def test_11_unexpired_and_invalid_expiry_are_never_selected(self):
        self.resources = [task(1, tags={**TAGS, "pdr:expires-at": "soon"}),
                          task(2, tags={**TAGS, "pdr:expires-at": "2026-12-12T00:00:00Z"})]
        plan = self.run_wd()
        self.assertNothing(plan)
        self.assertEqual((len(plan.invalid_expiry), plan.not_expired), (1, 1))

    def test_12_action_limit(self):
        self.resources = [*(endpoint(i) for i in range(30)), vpc()]
        plan = self.run_wd()
        self.assertEqual(len(self.calls), watchdog.ACTION_LIMIT)
        self.assertIn("action-limit", self.alerts(plan))
        self.assertEqual(self.record()["status"], "released")

    def test_time_limit_stops_new_calls(self):
        plan = self.run_wd(deadline=self.clock.mono() + watchdog.TIME_RESERVE_S - 1)
        self.assertNothing(plan, "time-limit")
        self.assertEqual(self.record()["status"], "released")

    def test_no_store_means_no_action(self):
        plan = watchdog.run(None, self.reg, self.clock(), "act", store=None)
        self.assertNothing(plan, "no-lease-store")
        self.assertEqual(len(plan.selected), 3)

    def test_audited_clean_deployments_are_not_watched(self):
        self.reg = Registry([Deployment(DEP, "us-east-1", "pdr-sim-x", PAST, "audited-clean")])
        self.assertNothing(self.run_wd())
        self.assertEqual(self.store.writes, [])

    def test_a78_an_audit_failed_deployment_is_watched_again(self):
        """A-78: when the independent audit disagrees, the registry says audit-failed and the
        watchdog acts on what is left, as for a destroyed deployment."""
        for status in ("audit-failed", "some-future-status"):
            with self.subTest(status=status):
                self.setUp()
                self.reg = Registry([Deployment(DEP, "us-east-1", "pdr-sim-x", PAST, status)])
                plan = self.run_wd()
                self.assertEqual(sorted(self.calls), ["arn:task/pdr-sim/t1", "vpce-1", "vpce-2"])
                self.assertEqual(len(plan.done), 3)


class ConcurrencyAndFailureTest(WatchdogLeaseCase):
    def test_13_two_invocations_one_acts(self):
        gate, real = threading.Barrier(2), L.Lease.acquire

        def acquire(lease, *a, **kw):
            gate.wait(5)
            return real(lease, *a, **kw)
        plans = []
        with mock.patch.object(L.Lease, "acquire", acquire):
            ts = [threading.Thread(target=lambda: plans.append(self.run_wd())) for _ in range(2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(10)
        self.assertEqual(len(plans), 2)
        # Once, not twice: either the second invocation found the lease busy, or it took it after
        # the release and its assessment under the lease found everything already stopping.
        self.assertEqual(sorted(self.calls), ["arn:task/pdr-sim/t1", "vpce-1", "vpce-2"])
        self.assertEqual(sum(len(p.done) for p in plans), 3)

    def test_14_watchdog_and_cleanup_race(self):
        gate, real = threading.Barrier(2), L.Lease.acquire
        results = {}

        def acquire(lease, *a, **kw):
            gate.wait(5)
            return real(lease, *a, **kw)

        def cleanup():
            try:
                L.Lease(self.store, DEP, L.Holder("cleanup", "run-c", 3600), 600, 180,
                        clock=self.clock, monotonic=self.clock.mono).acquire()
                results["cleanup"] = "held"
            except L.LeaseBusy:
                results["cleanup"] = "busy"
        with mock.patch.object(L.Lease, "acquire", acquire):
            t = threading.Thread(target=cleanup)
            t.start()
            plan = self.run_wd()
            t.join(10)
        watchdog_held = "acquired" in plan.leases[DEP]
        self.assertTrue(watchdog_held or results["cleanup"] == "held")
        self.assertEqual(len(self.calls), 3 if watchdog_held else 0)
        if watchdog_held and results["cleanup"] == "held":
            # never at the same time: the cleanup took it only after the watchdog's release
            events = [(h["kind"], h["event"]) for h in self.record()["history"]]
            self.assertEqual(events[-1], ("cleanup", "acquired after release"))
            self.assertEqual(events[-2], ("watchdog", "released"))

    def test_15_lease_taken_over_between_actions(self):
        def steal(r):
            key = L.key_for(DEP)
            body, _ = self.store.objects[key]
            rec = json.loads(body)
            rec["holder"] = {"kind": "cleanup", "owner_id": "x", "run_id": "run-c", "max_runtime_s": 3600}
            self.store.objects[key] = (json.dumps(rec).encode(), '"stolen"')
        self.on_act = steal
        plan = self.run_wd()
        self.assertEqual(len(self.calls), 1)  # no later call
        self.assertIn("lease-lost", self.alerts(plan))
        self.assertEqual(json.loads(self.store.objects[L.key_for(DEP)][0])["holder"]["kind"], "cleanup")

    def test_16_s3_unavailable(self):
        self.store.read_fails = True
        self.assertEqual(self.run_wd().done, [])
        self.assertIn("lease-unavailable", self.alerts(self.run_wd()))
        self.store.read_fails = False
        self.store.fail_next = 1
        plan = self.run_wd()
        self.assertEqual((self.calls, self.alerts(plan)), ([], ["lease-unavailable"]))

    def test_16_intent_write_unavailable_stops_the_calls(self):
        real, failed = L.Lease.intent, []

        def intent(lease, op, **kw):
            if len(self.calls) == 1 and not failed:  # one transient failure: the next write would succeed
                failed.append(op)
                self.store.fail_next = 1
            return real(lease, op, **kw)
        with mock.patch.object(L.Lease, "intent", intent):
            plan = self.run_wd()
        self.assertEqual(len(self.calls), 1)  # an unknown outcome stops the calls; it is never retried
        self.assertIn("lease-lost", self.alerts(plan))

    def test_17_ambiguous_acquisition_never_acts_twice(self):
        self.store.ambiguous_next = 1  # the create lands, the response is lost
        plan = self.run_wd()
        self.assertEqual(self.calls, [])
        self.assertIn("lease-unavailable", self.alerts(plan))
        self.clock.advance(200)  # the orphan lease (another run ID) is still valid
        self.assertEqual(self.run_wd().done, [])
        self.clock.advance(300 + 60 - 200 + 1)  # expired and its 120 s runtime bound long passed
        self.run_wd()
        self.assertEqual(len(self.calls), 3)

    def test_18_lambda_timeout_then_takeover(self):
        dead = L.Lease(self.store, DEP, L.Holder("watchdog", "req-0", 120), 300, 60,
                       clock=self.clock, monotonic=self.clock.mono)
        dead.acquire()
        dead.intent("ecs:StopTask arn:task/pdr-sim/t1")  # then the platform stopped it
        self.clock.advance(120 + 60 + 1)
        self.assertIn("expired-but-held", self.alerts(self.run_wd()))  # TTL 300 s not over
        self.clock.advance(300 + 60 - 181 + 1)
        self.run_wd()
        self.assertEqual(len(self.calls), 3)
        self.assertIn("takeover from watchdog (runtime bound elapsed)", [h["event"] for h in self.record()["history"]])

    def test_a_failed_call_does_not_stop_the_others_and_the_lease_is_released(self):
        def fail_first(r):
            if len(self.calls) == 1:
                raise RuntimeError("DependencyViolation")
        self.on_act = fail_first
        plan = self.run_wd()
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(len(plan.errors), 1)
        self.assertEqual(self.record()["outcome"], "watchdog: 2 actions, 1 errors")

    def test_handler_refuses_a_bad_window(self):
        env = {"PDR_REGISTRY_URI": "s3://pdr-tfstate-sim/registry/deployments.json", "PDR_WATCHDOG_ECS_WINDOW_S": "10"}
        with mock.patch.dict(os.environ, env):
            out = watchdog.handler({}, None)
        self.assertEqual(out["mode"], "dry-run")
        self.assertIn("outside", out["error"])


class PolicyCrossCheckTest(unittest.TestCase):
    """W1 and W2 (D-79): the policy names exactly what the code calls, and the code calls nothing
    else. Read from the Terraform source (the policy) and the module source (the calls)."""

    MAIN = (ROOT / "infra/terraform/modules/iam-guardrails/main.tf").read_text()
    CODE = (ROOT / "lifecycle/pdr_lifecycle/watchdog.py").read_text()

    def test_w1_actions_match_the_code(self):
        import re
        block = re.search(r"watchdog_actions = \[(.*?)\]", self.MAIN, re.DOTALL).group(1)
        policy = set(re.findall(r'"([a-z0-9]+:[A-Za-z]+)"', block))
        code = {v.split()[0] for v in watchdog.ACTIONS.values()}
        self.assertEqual(policy, code)
        self.assertEqual(len(policy), 6)
        calls = set(re.findall(r'c\("(\w+)"\)\.(\w+)\(', self.CODE))
        self.assertEqual(calls, {("ecs", "stop_task"), ("rds", "delete_db_instance"), ("ec2", "delete_nat_gateway"),
                                 ("ec2", "delete_vpc_endpoints"), ("elbv2", "delete_load_balancer"),
                                 ("ec2", "release_address")})

    def test_w2_reads_match_the_code(self):
        import re
        sfn_calls = set(re.findall(r'(?:sfn, |sfn\.)"?(list_\w+)', self.CODE))
        self.assertEqual(sfn_calls, {"list_state_machines", "list_tags_for_resource", "list_executions"})
        for action in ("states:ListStateMachines", "states:ListTagsForResource", "states:ListExecutions"):
            self.assertIn(f'"{action}"', self.MAIN)
        self.assertNotIn("states:StopExecution\"", self.MAIN.split("watchdog_policy = {", 1)[1])  # W3 deferred

    def test_holder_bound_is_the_lambda_timeout(self):
        import re
        tf = (ROOT / "infra/terraform/modules/budget-guardrails/main.tf").read_text()
        fn = tf[tf.index('resource "aws_lambda_function" "watchdog"'):]
        self.assertEqual(int(re.search(r"timeout\s*=\s*(\d+)", fn).group(1)), watchdog.MAX_RUNTIME_S)


if __name__ == "__main__":
    unittest.main()
