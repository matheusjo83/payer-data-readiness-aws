"""The deployment lease (A-71, D-77, D-78): concurrency, simultaneous acquisition, expiry,
heartbeat, abrupt interruption, ownership loss, a stale process resuming, S3 outage and partial
failure. Standard library only: an in-memory store with S3's documented conditional-write
behaviour (412 on a failed precondition, 404 on If-Match of an absent key) and fault injection.
The S3 adapter is also exercised against moto in process when moto is installed (adapters job).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import lease as L

try:
    import boto3
    from moto import mock_aws
except ImportError:  # pragma: no cover
    mock_aws = None

T0 = dt.datetime(2026, 12, 11, 12, 0, tzinfo=dt.UTC)
DEP = "c1-smoke-20261211"


class MemoryStore:
    """S3 conditional writes, with fault injection. There is no delete: no role may delete a lease."""

    def __init__(self):
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.lock = threading.Lock()
        self.n = 0
        self.writes: list[tuple[str, str]] = []  # (key, etag) of every accepted write
        self.refused = 0
        self.fail_next = 0  # Unavailable before the write
        self.ambiguous_next = 0  # the write lands, the caller sees Unavailable
        self.read_fails = False

    def get(self, key):
        if self.read_fails:
            raise L.Unavailable("read timeout")
        with self.lock:
            return self.objects.get(key)

    def put(self, key, body, *, if_none_match=False, if_match=None):
        assert if_none_match or if_match, "an unconditional lease write"
        with self.lock:
            if self.fail_next:
                self.fail_next -= 1
                raise L.Unavailable("connection reset")
            cur = self.objects.get(key)
            if if_none_match and cur is not None:
                self.refused += 1
                raise L.PreconditionFailed(412)
            if if_match is not None:
                if cur is None:
                    raise L.NotFound(404)
                if cur[1] != if_match:
                    self.refused += 1
                    raise L.PreconditionFailed(412)
            self.n += 1
            etag = f'"e{self.n}"'
            self.objects[key] = (body, etag)
            self.writes.append((key, etag))
            if self.ambiguous_next:
                self.ambiguous_next -= 1
                raise L.Unavailable("timeout after send")
            return etag

    def record(self, dep=DEP):
        return json.loads(self.objects[L.key_for(dep)][0])


class Clock:
    def __init__(self, t=T0):
        self.t, self.mono = t, 1000.0

    def __call__(self):
        return self.t

    def monotonic(self):
        return self.mono

    def advance(self, seconds):
        self.t += dt.timedelta(seconds=seconds)
        self.mono += seconds


def make(store, clock, kind="cleanup", run="101", ttl=600, safety=120, runtime=3600):
    return L.Lease(store, DEP, L.Holder(kind, run, runtime), ttl, safety, clock, clock.monotonic)


class AcquisitionTest(unittest.TestCase):
    def setUp(self):
        self.s, self.c = MemoryStore(), Clock()

    def test_first_acquisition_creates_generation_one(self):
        a = make(self.s, self.c)
        rec = a.acquire()
        self.assertEqual((rec["generation"], rec["status"], rec["holder"]["kind"]), (1, "held", "cleanup"))
        self.assertTrue(a.held)
        self.assertEqual(self.s.record()["expires_at"], "2026-12-11T12:10:00Z")

    def test_simultaneous_acquisition_has_exactly_one_winner(self):
        for _ in range(20):
            s, c = MemoryStore(), Clock()
            leases = [make(s, c, run=str(i)) for i in range(8)]
            barrier, won, busy = threading.Barrier(8), [], []

            def go(x, barrier=barrier, won=won, busy=busy):
                barrier.wait()
                try:
                    x.acquire()
                    won.append(x)
                except L.LeaseBusy:
                    busy.append(x)

            threads = [threading.Thread(target=go, args=(x,)) for x in leases]
            [t.start() for t in threads]
            [t.join() for t in threads]
            self.assertEqual(len(won), 1)
            self.assertEqual(len(busy), 7)
            self.assertEqual(s.record()["holder"]["owner_id"], won[0].holder.owner_id)

    def test_valid_lease_of_another_holder_is_busy(self):
        make(self.s, self.c, kind="campaign").acquire()
        with self.assertRaises(L.LeaseBusy):
            make(self.s, self.c).acquire()

    def test_expiry_alone_never_authorizes_a_takeover(self):
        make(self.s, self.c, kind="campaign", runtime=36000).acquire()
        self.c.advance(600 + L.SKEW_S + 1)  # expired, holder bound not elapsed, no external proof
        with self.assertRaisesRegex(L.LeaseBusy, "not proven inactive"):
            make(self.s, self.c).acquire()
        with self.assertRaisesRegex(L.LeaseBusy, "still active"):
            make(self.s, self.c).acquire(holder_inactive=lambda rec: False)
        self.assertEqual(self.s.record()["generation"], 1)

    def test_takeover_with_external_proof_or_runtime_bound(self):
        make(self.s, self.c, kind="campaign", runtime=36000).acquire()
        self.c.advance(700)
        b = make(self.s, self.c)
        rec = b.acquire(holder_inactive=lambda r: True)
        self.assertEqual(rec["generation"], 2)
        self.assertIn("takeover from campaign (external check)", rec["history"][-1]["event"])
        # the watchdog's own bound: a Lambda cannot outlive its timeout
        s, c = MemoryStore(), Clock()
        make(s, c, kind="watchdog", ttl=600, runtime=120).acquire()
        c.advance(600 + L.SKEW_S)
        rec = make(s, c).acquire()
        self.assertIn("runtime bound elapsed", rec["history"][-1]["event"])

    def test_released_lease_is_taken_with_a_new_generation(self):
        a = make(self.s, self.c)
        a.acquire()
        a.release("clean")
        self.assertEqual(self.s.record()["status"], "released")
        rec = make(self.s, self.c, kind="watchdog", runtime=120).acquire()
        self.assertEqual(rec["generation"], 2)

    def test_corrupt_or_foreign_object_is_never_overwritten(self):
        self.s.objects[L.key_for(DEP)] = (b"not json", '"x"')
        with self.assertRaises(L.LeaseCorrupt):
            make(self.s, self.c).acquire()
        self.s.objects[L.key_for(DEP)] = (json.dumps({"schema": 1, "deployment_id": "other"}).encode(), '"y"')
        with self.assertRaises(L.LeaseCorrupt):
            make(self.s, self.c).acquire()
        self.assertEqual(self.s.writes, [])

    def test_holder_validation(self):
        with self.assertRaises(ValueError):
            L.Holder("admin", "1", 60)
        with self.assertRaises(ValueError):
            L.Holder("cleanup", "1", 0)
        with self.assertRaises(ValueError):
            L.Lease(self.s, DEP, L.Holder("cleanup", "1", 60), 100, 100)


class HolderTest(unittest.TestCase):
    def setUp(self):
        self.s, self.c = MemoryStore(), Clock()
        self.a = make(self.s, self.c)
        self.a.acquire()

    def test_heartbeat_extends_expiry_on_the_current_version(self):
        self.c.advance(300)
        etag = self.s.objects[L.key_for(DEP)][1]
        self.a.renew()
        self.assertNotEqual(self.s.objects[L.key_for(DEP)][1], etag)
        self.assertEqual(self.s.record()["expires_at"], "2026-12-11T12:15:00Z")
        self.assertEqual(self.s.record()["generation"], 1)

    def test_intent_is_a_fencing_write(self):
        gen = self.a.intent("ec2:DeleteVpc vpc-1")
        self.assertEqual(gen, 1)
        self.assertEqual(self.s.record()["intent"]["operation"], "ec2:DeleteVpc vpc-1")
        self.c.advance(450)  # 600 ttl - 120 safety: 30 s left of local validity
        with self.assertRaises(L.LeaseLost):
            self.a.ensure(min_remaining_s=60)
        self.a.intent("rds:DeleteDBInstance db-1", min_remaining_s=60)  # renews, then enough is left

    def test_ownership_loss_stops_every_write(self):
        self.c.advance(700)
        b = make(self.s, self.c)
        b.acquire(holder_inactive=lambda r: True)
        theirs = self.s.objects[L.key_for(DEP)]
        for op in (self.a.renew, lambda: self.a.intent("ec2:DeleteSubnet s-1"), lambda: self.a.release("x")):
            with self.assertRaises(L.LeaseLost):
                op()
        self.assertEqual(self.s.objects[L.key_for(DEP)], theirs)
        self.assertFalse(self.a.held)

    def test_stale_process_resuming_cannot_write(self):
        """A paused for longer than its lease; B took over; A wakes up and tries to continue."""
        self.c.advance(3600 + L.SKEW_S + 1)  # A's own runtime bound elapsed: B may take over
        b = make(self.s, self.c, kind="watchdog", runtime=120)
        b.acquire()
        before = list(self.s.writes)
        with self.assertRaises(L.LeaseLost):
            self.a.intent("ec2:DeleteVpc vpc-1")
        self.assertEqual(self.s.writes, before)
        self.assertEqual(self.s.record()["holder"]["kind"], "watchdog")

    def test_abrupt_interruption_then_recovery(self):
        """A dies without releasing: nobody takes over before the expiry and a proof."""
        with self.assertRaises(L.LeaseBusy):
            make(self.s, self.c).acquire(holder_inactive=lambda r: True)  # not expired yet
        self.c.advance(601 + L.SKEW_S)
        rec = make(self.s, self.c).acquire(holder_inactive=lambda r: True)  # the GitHub run is terminal
        self.assertEqual(rec["generation"], 2)

    def test_s3_unavailable_blocks_new_steps_then_counts_as_lost(self):
        self.s.fail_next = 1
        with self.assertRaises(L.LeaseUnavailable):
            self.a.renew()
        self.assertTrue(self.a.held)  # still within the local deadline
        self.c.advance(500)  # past ttl - safety since the last successful send
        self.s.fail_next = 1
        with self.assertRaises(L.LeaseLost):
            self.a.renew()
        with self.assertRaises(L.LeaseLost):
            self.a.intent("anything")

    def test_s3_read_outage_during_acquisition(self):
        self.s.read_fails = True
        with self.assertRaises(L.LeaseUnavailable):
            make(self.s, self.c).acquire()

    def test_ambiguous_write_is_recovered_by_the_same_owner(self):
        self.s.ambiguous_next = 1
        with self.assertRaises(L.LeaseUnavailable):
            self.a.renew()  # landed, response lost: the local ETag is stale
        self.a.renew()  # 412, re-read shows this owner and generation: adopted
        self.assertEqual(self.s.record()["holder"]["owner_id"], self.a.holder.owner_id)

    def test_ambiguous_create_is_adopted_on_retry(self):
        s, c = MemoryStore(), Clock()
        x = make(s, c)
        s.ambiguous_next = 1
        with self.assertRaises(L.LeaseUnavailable):
            x.acquire()
        rec = x.acquire()
        self.assertEqual(rec["holder"]["owner_id"], x.holder.owner_id)
        self.assertEqual(len(s.writes), 1)

    def test_runtime_bound_needs_the_skew_allowance_too(self):
        """Found by tools/checks/lease_mutations.py (no-clock-skew-allowance)."""
        rec = self.s.record()
        bound = rec["holder"]["max_runtime_s"]
        last = dt.datetime.fromisoformat(rec["renewed_at"])
        self.assertFalse(L.proven_inactive_by_runtime(rec, last + dt.timedelta(seconds=bound + L.SKEW_S - 1)))
        self.assertTrue(L.proven_inactive_by_runtime(rec, last + dt.timedelta(seconds=bound + L.SKEW_S)))

    def test_held_ends_at_the_local_deadline_without_any_write(self):
        """Found by the mutation run (held-ignores-deadline): a silent holder stops counting itself
        as the owner at send time + ttl - safety, whatever S3 says."""
        self.c.advance(600 - 120 - 1)
        self.assertTrue(self.a.held)
        self.c.advance(1)
        self.assertFalse(self.a.held)
        with self.assertRaises(L.LeaseLost):
            self.a.ensure()

    def test_intent_refused_without_the_minimum_validity(self):
        """Found by the mutation run (intent-ignores-remaining-validity)."""
        self.assertEqual(self.a.intent("delete x", min_remaining_s=60), self.a.generation)
        with self.assertRaises(L.LeaseLost):
            self.a.intent("delete y", min_remaining_s=600 - 120 + 1)  # more than a fresh write can give

    def test_adopt_refuses_a_forged_owner_with_the_right_generation(self):
        """Found by the mutation run (adopt-without-owner-check): the generation alone is not
        ownership."""
        own = self.a.ownership()
        forged = {**own, "owner_id": "f" * 32}
        with self.assertRaises(L.LeaseLost):
            L.Lease.adopt(self.s, forged, L.Holder("cleanup", "999", 3600, owner_id="f" * 32), 600, 120,
                          self.c, self.c.monotonic)

    def test_ambiguous_release_is_recognized_on_retry(self):
        self.s.ambiguous_next = 1
        with self.assertRaises(L.LeaseUnavailable):
            self.a.release("clean")  # landed, response lost
        rec = self.a.release("clean")  # 412, re-read shows our own release: done, not "lost"
        self.assertEqual((rec["status"], self.s.record()["status"]), ("released", "released"))
        self.assertFalse(self.a.held)
        writes = len(self.s.writes)
        b = make(self.s, self.c, run="other")
        b.acquire()  # a released lease is free: no proof needed
        self.assertEqual(len(self.s.writes), writes + 1)
        with self.assertRaises(L.LeaseLost):
            self.a.release("clean")  # never again once another holder took it

    def test_release_only_by_the_owner_and_never_a_delete(self):
        own = self.a.ownership()
        stranger = L.Holder("cleanup", "999", 3600)
        with self.assertRaises(L.LeaseLost):
            L.Lease.adopt(self.s, own, stranger, 600, 120, self.c, self.c.monotonic)
        forged = {**own, "generation": own["generation"] + 1}
        with self.assertRaises(L.LeaseLost):
            L.Lease.adopt(self.s, forged, self.a.holder, 600, 120, self.c, self.c.monotonic)
        verify = L.Lease.adopt(self.s, own, self.a.holder, 600, 120, self.c, self.c.monotonic)
        verify.release("clean")
        self.assertEqual(self.s.record()["status"], "released")
        self.assertIn(L.key_for(DEP), self.s.objects)  # overwritten, not deleted

    def test_heartbeat_thread_renews_and_reports_loss(self):
        ticks = threading.Semaphore(0)
        lost = []

        def sleep(_):
            ticks.acquire()
            return False

        hb = L.Heartbeat(self.a, 1, lost.append, sleep=sleep)
        with hb:
            ticks.release()
            for _ in range(200):
                if hb.renewals:
                    break
                threading.Event().wait(0.01)
            self.assertEqual(hb.renewals, 1)
            # another holder takes over (forced: test-only rewrite of the object)
            body = json.loads(self.s.objects[L.key_for(DEP)][0])
            body["holder"]["owner_id"] = "intruder"
            self.s.objects[L.key_for(DEP)] = (json.dumps(body).encode(), '"other"')
            ticks.release()
            for _ in range(200):
                if lost:
                    break
                threading.Event().wait(0.01)
            ticks.release()
        self.assertEqual(len(lost), 1)
        self.assertIn("stop", lost[0])

    def test_history_is_bounded(self):
        for _ in range(50):
            self.a.renew()
        self.assertLessEqual(len(self.s.record()["history"]), L.HISTORY)


class ConcurrencyTest(unittest.TestCase):
    def test_heartbeats_and_intents_from_two_threads_never_lose_the_lease(self):
        s, c = MemoryStore(), Clock()
        a = make(s, c)
        a.acquire()
        errors = []

        def work(n):
            try:
                for i in range(100):
                    (a.renew if n else a.intent)(*(() if n else (f"op-{i}",)))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=work, args=(n,)) for n in (0, 1)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        self.assertEqual(s.refused, 0)


@unittest.skipIf(mock_aws is None, "moto not installed (adapters job)")
class S3StoreTest(unittest.TestCase):
    def setUp(self):
        os.environ.update({k: "testing" for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")})
        os.environ.update(AWS_DEFAULT_REGION="us-east-1")
        os.environ.pop("AWS_PROFILE", None)
        self.m = mock_aws()
        self.m.start()
        self.s3 = boto3.client("s3", region_name="us-east-1")
        self.s3.create_bucket(Bucket="pdr-tfstate-sim")
        self.s3.put_bucket_versioning(Bucket="pdr-tfstate-sim", VersioningConfiguration={"Status": "Enabled"})
        self.store = L.S3Store(self.s3, "pdr-tfstate-sim")

    def tearDown(self):
        self.m.stop()

    def test_conditional_writes_map_to_the_protocol(self):
        c = Clock()
        a, b = make(self.store, c), make(self.store, c, run="202")
        a.acquire()
        with self.assertRaises(L.LeaseBusy):
            b.acquire()
        a.renew()
        a.intent("ecs:StopTask t-1")
        c.advance(700)
        b.acquire(holder_inactive=lambda r: True)
        with self.assertRaises(L.LeaseLost):
            a.renew()
        rec = L.read(self.store, DEP)
        self.assertEqual((rec["generation"], rec["holder"]["run_id"]), (2, "202"))
        with self.assertRaises(L.NotFound):
            self.store.put("leases/absent.json", b"{}", if_match='"nope"')
        with self.assertRaises(ValueError):
            self.store.put("leases/x.json", b"{}")

    def test_error_classification(self):
        class E(Exception):
            def __init__(self, code, status):
                self.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}
        self.assertIsInstance(L.S3Store._classify(E("ConditionalRequestConflict", 409)), L.PreconditionFailed)
        self.assertIsInstance(L.S3Store._classify(E("PreconditionFailed", 412)), L.PreconditionFailed)
        self.assertIsInstance(L.S3Store._classify(E("NoSuchKey", 404)), L.NotFound)
        self.assertIsInstance(L.S3Store._classify(E("SlowDown", 503)), L.Unavailable)
        self.assertIsInstance(L.S3Store._classify(TimeoutError("read timeout")), L.Unavailable)


if __name__ == "__main__":
    unittest.main()
