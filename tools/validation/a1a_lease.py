#!/usr/bin/env python3
"""A1a: the lease protocol and the W4 bucket policy against the real state bucket (operator session).

Usage: a1a_lease.py --bucket NAME --policy-sha256 HEX --out FILE [--token HEX]

Writes only `leases/a1-validation-20261212-<token>.json` and its `-race` variant; every S3 call
goes through `guard()`, which refuses any other key. No SDK retries (they would hide conflicts
and change the operation count). Stops at the first unexpected outcome. The bucket name and the
account are never written to the output. The plain-HTTP check is not run: a signed request over
plain HTTP would expose the signature and the session token (see the A1a record).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import secrets
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lifecycle"))
from pdr_lifecycle import lease as L

DATE = "20261212"
KEY_RE = re.compile(rf"^leases/a1-validation-{DATE}-[0-9a-f]{{8}}(-race)?\.json$")
OPS: Counter = Counter()
LOG: list[dict] = []


class Stop(Exception):
    pass


def now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds")


def classify(exc: Exception) -> tuple[int | None, str, str]:
    """(HTTP status, error code, class): authorization, concurrency, precondition, connectivity, other."""
    if isinstance(exc, ClientError):
        meta = exc.response.get("ResponseMetadata") or {}
        code = (exc.response.get("Error") or {}).get("Code", "")
        status = meta.get("HTTPStatusCode")
        if code == "AccessDenied" or status == 403:
            return status, code, "authorization"
        if code == "ConditionalRequestConflict" or status == 409:
            return status, code, "concurrency"
        if code == "PreconditionFailed" or status == 412:
            return status, code, "precondition"
        if code in ("ExpiredToken", "ExpiredTokenException", "InvalidToken"):
            return status, code, "credentials"
        return status, code, "other"
    if isinstance(exc, BotoCoreError):
        return None, type(exc).__name__, "connectivity"
    return None, type(exc).__name__, "other"


class Guarded:
    def __init__(self, session, bucket: str, keys: set[str]):
        self.bucket, self.keys = bucket, keys
        self.session = session
        self.c = self.client()

    def client(self):
        return self.session.client("s3", config=Config(retries={"total_max_attempts": 1}, region_name="us-east-1"))

    def guard(self, key: str) -> str:
        if key not in self.keys or not KEY_RE.match(key):
            raise Stop(f"refused: key outside the A1a scope ({key[:40]}...)")
        return key

    def call(self, op: str, key: str, client=None, **kw) -> dict:
        self.guard(key)
        OPS[op] += 1
        fn = getattr(client or self.c, op)
        t0 = time.monotonic()
        try:
            r = fn(Bucket=self.bucket, Key=key, **kw)
            out = {"status": r["ResponseMetadata"]["HTTPStatusCode"], "code": "", "class": "ok",
                   "etag": r.get("ETag"), "version": r.get("VersionId"), "response": r}
        except (ClientError, BotoCoreError) as exc:  # classified; anything else propagates
            s, code, cls = classify(exc)
            out = {"status": s, "code": code, "class": cls, "etag": None, "version": None, "response": None}
        out["ms"] = round((time.monotonic() - t0) * 1000, 1)
        return out


class RecordingStore(L.S3Store):
    """The project's S3 store, through the guard, recording each call."""

    def __init__(self, g: Guarded):
        super().__init__(g.c, g.bucket)
        self.g = g

    def get(self, key):
        self.g.guard(key)
        OPS["get_object"] += 1
        return super().get(key)

    def put(self, key, body, *, if_none_match=False, if_match=None):
        self.g.guard(key)
        OPS["put_object"] += 1
        etag = super().put(key, body, if_none_match=if_none_match, if_match=if_match)
        LOG.append({"via": "pdr_lifecycle.lease", "key": key, "if_none_match": if_none_match,
                    "if_match": bool(if_match), "status": 200, "etag": etag, "at": now()})
        return etag


def body(dep: str, status: str, gen: int, who: str) -> bytes:
    return json.dumps({"schema": L.SCHEMA, "deployment_id": dep, "status": status, "generation": gen,
                       "holder": {"kind": "breakglass", "run_id": "a1a", "owner_id": who}, "a1a": True}).encode()


def step(n: int, name: str, res: dict, expect_status: int, expect_class: str) -> dict:
    ok = res["status"] == expect_status and res["class"] == expect_class
    row = {"step": n, "name": name, "status": res["status"], "code": res["code"], "class": res["class"],
           "etag": res.get("etag"), "version": res.get("version"), "ms": res.get("ms"),
           "expected": f"{expect_status} {expect_class}", "pass": ok, "at": now()}
    LOG.append(row)
    print(f"step {n:2} {'PASS' if ok else 'FAIL'} {name}: {res['status']} {res['code'] or res['class']}")
    if not ok:
        raise Stop(f"step {n} ({name}): got {res['status']} {res['code']} ({res['class']}), expected {expect_status} {expect_class}")
    return row


def race(g: Guarded, key: str, dep: str, rnd: int, cond: dict, n: int = 2) -> dict:
    barrier = threading.Barrier(n)
    clients = [g.client() for _ in range(n)]
    results: list[dict | None] = [None] * n

    def go(i):
        barrier.wait()
        results[i] = g.call("put_object", key, client=clients[i], Body=body(dep, "held", rnd, f"p{i}"), **cond)

    t0 = time.monotonic()
    th = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    [t.start() for t in th]
    [t.join() for t in th]
    dur = round((time.monotonic() - t0) * 1000, 1)
    wins = [i for i, r in enumerate(results) if r["class"] == "ok"]
    conflicts = [i for i, r in enumerate(results) if r["class"] in ("precondition", "concurrency")]
    head = g.call("get_object", key)
    stored = json.loads(head["response"]["Body"].read()) if head["class"] == "ok" else None
    row = {"round": rnd, "condition": "If-None-Match: *" if "IfNoneMatch" in cond else "If-Match: <same ETag>",
           "participants": n, "attempts": [{"p": i, "status": r["status"], "code": r["code"], "class": r["class"],
                                            "ms": r["ms"]} for i, r in enumerate(results)],
           "wins": len(wins), "refusals": len(conflicts), "duration_ms": dur,
           "final_etag": head.get("etag"), "final_owner": (stored or {}).get("holder", {}).get("owner_id"),
           "winner": f"p{wins[0]}" if len(wins) == 1 else None}
    row["pass"] = len(wins) == 1 and len(conflicts) == n - 1 and row["final_owner"] == row["winner"]
    print(f"race {rnd:2} {'PASS' if row['pass'] else 'FAIL'} wins={len(wins)} refusals={len(conflicts)} "
          f"codes={[a['status'] for a in row['attempts']]} {dur} ms")
    if not row["pass"]:
        raise Stop(f"race round {rnd}: {row['attempts']}")
    return row


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--bucket", required=True)
    a.add_argument("--policy-sha256", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--token", default=secrets.token_hex(4))
    a.add_argument("--profile", default="pessoal", help="empty: environment credentials (offline rehearsal only)")
    args = a.parse_args()
    if not re.fullmatch(r"[0-9a-f]{8}", args.token):
        raise SystemExit("token must be 8 hex characters")
    dep, race_dep = f"a1-validation-{DATE}-{args.token}", f"a1-validation-{DATE}-{args.token}-race"
    key, race_key = L.key_for(dep), L.key_for(race_dep)
    session = boto3.Session(profile_name=args.profile or None, region_name="us-east-1")
    g = Guarded(session, args.bucket, {key, race_key})
    rounds: list[dict] = []
    report = {"token": args.token, "keys": [key, race_key], "started": now(), "steps": LOG, "rounds": rounds}
    stopped = None
    try:
        # pre-checks (read-only)
        OPS["get_bucket_policy"] += 1
        pol = json.loads(g.c.get_bucket_policy(Bucket=args.bucket)["Policy"])
        canon = hashlib.sha256(json.dumps(pol, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if canon != args.policy_sha256:
            raise Stop("bucket policy differs from the applied one")
        OPS["get_bucket_versioning"] += 1
        if g.c.get_bucket_versioning(Bucket=args.bucket).get("Status") != "Enabled":
            raise Stop("versioning is not enabled")
        OPS["list_objects_v2"] += 1
        before = [o["Key"] for o in g.c.list_objects_v2(Bucket=args.bucket, Prefix="leases/").get("Contents", [])]
        if before:
            raise Stop(f"{len(before)} object(s) already under leases/")
        for k in (key, race_key):
            r = g.call("head_object", k)
            if r["status"] != 404:
                raise Stop("a test key already exists")
        report["policy_sha256_before"] = canon

        store = RecordingStore(g)
        holder = L.Holder("breakglass", "a1a", 900, owner_id=f"a1a-{args.token}")
        lease = L.Lease(store, dep, holder, ttl_s=600, safety_s=60)
        # 1. acquisition with If-None-Match: * (the project's code)
        rec = lease.acquire()
        first = g.call("head_object", key)
        step(1, "acquire with If-None-Match: * (pdr_lifecycle.lease); object present", first, 200, "ok")
        etag1, ver1 = first["etag"], first["response"]["VersionId"]
        LOG[-1].update(etag=etag1, version=ver1, generation=rec.get("generation"))
        # 2. second acquisition refused
        step(2, "second If-None-Match: * on the existing key",
             g.call("put_object", key, Body=body(dep, "held", 99, "intruder"), IfNoneMatch="*"), 412, "precondition")
        # 3. renewal with If-Match (the project's code)
        rec = lease.renew()
        cur = g.call("head_object", key)
        step(3, "renew with If-Match: <ETag> (pdr_lifecycle.lease); object present", cur, 200, "ok")
        if cur["etag"] == etag1:
            raise Stop("renewal did not change the ETag")
        # 4. stale ETag
        step(4, "write with the stale ETag of step 1",
             g.call("put_object", key, Body=body(dep, "held", 99, "stale"), IfMatch=etag1), 412, "precondition")
        # 5. unconditional write
        step(5, "write without a condition", g.call("put_object", key, Body=body(dep, "held", 99, "plain")), 403,
             "authorization")
        # 6. If-Match: *
        step(6, "write with If-Match: *", g.call("put_object", key, Body=body(dep, "held", 99, "star"), IfMatch="*"),
             403, "authorization")
        # 7. If-None-Match other than *
        step(7, "write with If-None-Match: <etag>",
             g.call("put_object", key, Body=body(dep, "held", 99, "inm"), IfNoneMatch=cur["etag"]), 403, "authorization")
        # 8. concurrency: round 1 the initial acquisition, rounds 2-10 renewals from one ETag
        rounds.append(race(g, race_key, race_dep, 1, {"IfNoneMatch": "*"}))
        for rnd in range(2, 11):
            rounds.append(race(g, race_key, race_dep, rnd, {"IfMatch": rounds[-1]["final_etag"]}))
        # 9. logical release (the project's code for the main key; a conditional write for the race key)
        rec = lease.release("a1a-validation")
        got = store.get(key)
        stored = json.loads(got[0]) if got else {}
        res = {"status": 200 if stored.get("status") == "released" else 0, "code": "", "class": "ok",
               "etag": got[1] if got else None}
        step(9, "logical release (pdr_lifecycle.lease); object reads back as released", res, 200, "ok")
        rel = g.call("put_object", race_key, Body=body(race_dep, "released", 11, "release"),
                     IfMatch=rounds[-1]["final_etag"])
        step(9, "logical release of the race key (If-Match)", rel, 200, "ok")
        # 10. deletions refused
        step(10, "DeleteObject on the key", g.call("delete_object", key), 403, "authorization")
        step(10, "DeleteObjectVersion on the version of step 1", g.call("delete_object", key, VersionId=ver1), 403,
             "authorization")
        # 11. plain HTTP: not run (see the docstring)
        LOG.append({"step": 11, "name": "plain HTTP", "pass": None, "status": None,
                    "note": "not run: a signed request over HTTP would expose the signature and the session token"})
        print("step 11 SKIP plain HTTP (not run safely; limitation recorded)")
    except Stop as exc:
        stopped = str(exc)
        print(f"STOPPED: {stopped}")
    except L.LeaseError as exc:
        stopped = f"lease protocol: {type(exc).__name__}: {exc}"
        print(f"STOPPED: {stopped}")
    finally:
        # 12. read-back (always, also after a stop)
        versions = {}
        for k in (key, race_key):
            OPS["list_object_versions"] += 1
            v = g.c.list_object_versions(Bucket=args.bucket, Prefix=k)
            versions[k] = {"versions": [{"id": x["VersionId"], "latest": x["IsLatest"], "size": x["Size"],
                                         "etag": x["ETag"]} for x in v.get("Versions", []) if x["Key"] == k],
                           "delete_markers": [x["VersionId"] for x in v.get("DeleteMarkers", []) if x["Key"] == k]}
        OPS["list_objects_v2"] += 1
        after = [o["Key"] for o in g.c.list_objects_v2(Bucket=args.bucket, Prefix="leases/").get("Contents", [])]
        OPS["get_bucket_policy"] += 1
        pol = json.loads(g.c.get_bucket_policy(Bucket=args.bucket)["Policy"])
        report.update(
            stopped=stopped, finished=now(), versions=versions, leases_after=sorted(after),
            other_leases_after=sorted(set(after) - {key, race_key}),
            policy_sha256_after=hashlib.sha256(json.dumps(pol, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            operations=dict(OPS), bytes_stored=sum(x["size"] for k in versions for x in versions[k]["versions"]))
        Path(args.out).write_text(json.dumps(report, indent=1, default=str).replace(args.bucket, "<state-bucket>"))
        print(f"step 12 read-back: {[(k[-15:], len(v['versions']), len(v['delete_markers'])) for k, v in versions.items()]}")
        print(f"operations: {dict(OPS)}")
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
