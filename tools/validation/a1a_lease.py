#!/usr/bin/env python3
"""A1a: the lease protocol and the W4 bucket policy against the real state bucket (operator session).

Usage:
  a1a_lease.py --bucket NAME --policy-sha256 HEX --out FILE [--token HEX]            (first run)
  a1a_lease.py --bucket NAME --policy-sha256 HEX --out FILE --token HEX \\
               --resume-from 7 --prior-report FILE                                   (resumption)

Writes only `leases/a1-validation-20261212-<token>.json` and its `-race` variant; every S3 call
goes through `guard()`, which refuses any other key. No SDK retries (they would hide conflicts
and change the operation count). Stops at the first unexpected outcome. The bucket name and the
account are never written to the output. The plain-HTTP check is not run: a signed request over
plain HTTP would expose the signature and the session token; by the owner's decision the
simulator result (B8) is the only evidence at A1a.

Resumption (approved after the first run stopped at step 6): only for a token listed in
RESUME_TOKENS, only from step 7, and only after the object of the first run is proven to be that
object (version IDs, ETags, MD5 of the bodies, owner, generation, history). The lease's expiry is
never used as a reason to take it over. The first run's report is read, never written.

Steps 6 and 7 (revised criterion, a decision taken after the first run): 403 AccessDenied is a
refusal, attributed to the bucket policy only when S3's message says the deny came from a
resource-based policy; 501 NotImplemented is a refusal by S3 that leaves W4 not shown; any 2xx is
a critical failure; any other outcome stops for investigation. No outcome is an automatic pass.

Concurrency: ten independent rounds on the race key only. Each round starts from a checked state
(absent for round 1, released by the previous round otherwise); two participants with their own
clients race the same conditional write; the winner releases with If-Match on its own ETag, which
resets the logical state without any delete.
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
RESUME_TOKENS = {"4a559e8d"}  # the only first run a resumption may continue
ROUNDS = 10
OPS: Counter = Counter()
LOG: list[dict] = []
W4_SHOWN = "explicit deny in a resource-based policy"


class Stop(Exception):
    pass


class Critical(Stop):
    """A protection accepted what it must refuse, or more than one participant acquired."""


def now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds")


def attribution(message: str) -> str:
    """Where S3 says an AccessDenied came from, without keeping the message (it names ARNs)."""
    m = (message or "").lower()
    for phrase in (W4_SHOWN, "explicit deny in an identity-based policy", "service control policy",
                   "session policy", "no identity-based policy allows"):
        if phrase in m:
            return phrase
    return "not stated"


def classify(exc: Exception) -> tuple[int | None, str, str, str]:
    """(HTTP status, error code, class, attribution). Classes: authorization, concurrency,
    precondition, not-implemented, credentials, connectivity, other."""
    if isinstance(exc, ClientError):
        meta = exc.response.get("ResponseMetadata") or {}
        err = exc.response.get("Error") or {}
        code, status = err.get("Code", ""), meta.get("HTTPStatusCode")
        if code == "AccessDenied" or status == 403:
            return status, code, "authorization", attribution(err.get("Message", ""))
        if code == "ConditionalRequestConflict" or status == 409:
            return status, code, "concurrency", ""
        if code == "PreconditionFailed" or status == 412:
            return status, code, "precondition", ""
        if code == "NotImplemented" or status == 501:
            return status, code, "not-implemented", ""
        if code in ("ExpiredToken", "ExpiredTokenException", "InvalidToken"):
            return status, code, "credentials", ""
        return status, code, "other", ""
    if isinstance(exc, BotoCoreError):
        return None, type(exc).__name__, "connectivity", ""
    return None, type(exc).__name__, "other", ""


class Guarded:
    def __init__(self, session, bucket: str, keys: set[str], owner: str | None = None):
        self.bucket, self.keys, self.owner = bucket, keys, owner
        self.session = session
        self.c = self.client()

    def client(self):
        c = self.session.client("s3", config=Config(retries={"total_max_attempts": 1}, region_name="us-east-1"))
        if self.owner:  # every S3 call also proves the bucket belongs to the expected account
            c.meta.events.register("before-parameter-build.s3.*",
                                   lambda params, **_: params.setdefault("ExpectedBucketOwner", self.owner))
        return c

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
            out = {"status": r["ResponseMetadata"]["HTTPStatusCode"], "code": "", "class": "ok", "attribution": "",
                   "etag": r.get("ETag"), "version": r.get("VersionId"), "response": r}
        except (ClientError, BotoCoreError) as exc:  # classified; anything else propagates
            s, code, cls, attr = classify(exc)
            out = {"status": s, "code": code, "class": cls, "attribution": attr, "etag": None, "version": None,
                   "response": None}
        out["ms"] = round((time.monotonic() - t0) * 1000, 1)
        return out

    def versions(self, key: str) -> dict:
        self.guard(key)
        OPS["list_object_versions"] += 1
        v = self.c.list_object_versions(Bucket=self.bucket, Prefix=key)
        return {"versions": [{"id": x["VersionId"], "latest": x["IsLatest"], "size": x["Size"], "etag": x["ETag"]}
                             for x in v.get("Versions", []) if x["Key"] == key],
                "delete_markers": [x["VersionId"] for x in v.get("DeleteMarkers", []) if x["Key"] == key]}

    def leases(self) -> list[str]:
        OPS["list_objects_v2"] += 1
        return sorted(o["Key"] for o in self.c.list_objects_v2(Bucket=self.bucket, Prefix="leases/").get("Contents", []))

    def policy_sha256(self) -> str:
        OPS["get_bucket_policy"] += 1
        pol = json.loads(self.c.get_bucket_policy(Bucket=self.bucket)["Policy"])
        return hashlib.sha256(json.dumps(pol, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class RecordingStore(L.S3Store):
    """The project's S3 store, through the guard, recording each call. `put_budget` (None: no
    limit) caps the writes, so a protocol-level second attempt stops instead of being sent."""

    def __init__(self, g: Guarded):
        super().__init__(g.c, g.bucket)
        self.g = g
        self.put_budget: int | None = None

    def get(self, key):
        self.g.guard(key)
        OPS["get_object"] += 1
        return super().get(key)

    def put(self, key, body, *, if_none_match=False, if_match=None):
        self.g.guard(key)
        if self.put_budget is not None:
            if self.put_budget <= 0:
                raise Stop("the lease code attempted a second write: no retries in this validation")
            self.put_budget -= 1
        OPS["put_object"] += 1
        etag = super().put(key, body, if_none_match=if_none_match, if_match=if_match)
        LOG.append({"via": "pdr_lifecycle.lease", "key": key, "if_none_match": if_none_match,
                    "if_match": bool(if_match), "status": 200, "etag": etag, "at": now()})
        return etag


def body(dep: str, status: str, gen: int, who: str) -> bytes:
    return json.dumps({"schema": L.SCHEMA, "deployment_id": dep, "status": status, "generation": gen,
                       "holder": {"kind": "breakglass", "run_id": "a1a", "owner_id": who}, "a1a": True}).encode()


def _row(n, name, res, expected, ok, **extra) -> dict:
    row = {"step": n, "name": name, "status": res["status"], "code": res["code"], "class": res["class"],
           "attribution": res.get("attribution", ""), "etag": res.get("etag"), "version": res.get("version"),
           "ms": res.get("ms"), "expected": expected, "pass": ok, "at": now(), **extra}
    LOG.append(row)
    return row


def step(n: int, name: str, res: dict, expect_status: int, expect_class: str) -> dict:
    ok = res["status"] == expect_status and res["class"] == expect_class
    row = _row(n, name, res, f"{expect_status} {expect_class}", ok)
    print(f"step {n:2} {'PASS' if ok else 'FAIL'} {name}: {res['status']} {res['code'] or res['class']}")
    if not ok:
        if res["class"] == "ok" and expect_class != "ok":
            raise Critical(f"step {n} ({name}): accepted with {res['status']}, expected {expect_status}")
        raise Stop(f"step {n} ({name}): got {res['status']} {res['code']} ({res['class']}), expected {expect_status} {expect_class}")
    return row


def shown_by(res: dict) -> str:
    return ("refused; W4 shown (S3 names a resource-based policy deny)" if res["attribution"] == W4_SHOWN
            else f"refused; W4 attribution not shown (S3 message: {res['attribution']})")


def refusal_step(n: int, name: str, res: dict) -> dict:
    """Steps 6 and 7 under the revised criterion. Never an automatic pass: the row says which
    protection the outcome shows."""
    if res["class"] == "ok":
        _row(n, name, res, "refused (403 or 501)", False, shows="critical: the write was accepted")
        print(f"step {n:2} CRITICAL {name}: accepted with {res['status']}")
        raise Critical(f"step {n} ({name}): write accepted with {res['status']}")
    if res["status"] == 403 and res["class"] == "authorization":
        shows = shown_by(res)
    elif res["status"] == 501 and res["class"] == "not-implemented":
        shows = "refused by S3 (501); W4 not shown by this operation"
    else:
        _row(n, name, res, "refused (403 or 501)", False, shows="unexpected outcome")
        print(f"step {n:2} FAIL {name}: {res['status']} {res['code'] or res['class']}")
        raise Stop(f"step {n} ({name}): unexpected {res['status']} {res['code']} ({res['class']})")
    row = _row(n, name, res, "refused (403 or 501)", True, shows=shows)
    print(f"step {n:2} REFUSED {name}: {res['status']} {res['code']} -> {shows}")
    return row


def deletion_step(n: int, name: str, res: dict) -> dict:
    row = step(n, name, res, 403, "authorization")
    row["shows"] = shown_by(res)
    print(f"        -> {row['shows']}")
    return row


def read_state(g: Guarded, key: str) -> dict:
    """The key as a lease reader sees it: absent, or status, owner, generation and ETag."""
    r = g.call("get_object", key)
    if r["status"] == 404:
        return {"state": "absent", "owner": None, "etag": None, "version": None}
    if r["class"] != "ok":
        raise Stop(f"read of {key[-20:]} failed: {r['status']} {r['code']} ({r['class']})")
    rec = json.loads(r["response"]["Body"].read())
    return {"state": rec.get("status"), "owner": (rec.get("holder") or {}).get("owner_id"),
            "generation": rec.get("generation"), "etag": r["etag"], "version": r["version"]}


def contest(g: Guarded, clients: list, key: str, dep: str, rnd: int, expected: dict, n: int = 2) -> dict:
    """One independent round on the race key (see the module docstring)."""
    t_round = time.monotonic()
    init = read_state(g, key)
    if init["state"] != expected["state"] or init["etag"] != expected["etag"]:
        raise Stop(f"race round {rnd}: initial state {init} differs from the expected {expected}")
    cond = {"IfNoneMatch": "*"} if init["state"] == "absent" else {"IfMatch": init["etag"]}
    barrier = threading.Barrier(n)
    results: list[dict] = [{}] * n
    owners = [f"r{rnd:02}-p{i}" for i in range(n)]

    def go(i):
        try:
            barrier.wait()
            results[i] = g.call("put_object", key, client=clients[i], Body=body(dep, "held", rnd, owners[i]), **cond)
        except Exception as exc:  # noqa: BLE001 - recorded as an outcome outside the protocol
            results[i] = {"status": None, "code": type(exc).__name__, "class": "other", "attribution": "",
                          "etag": None, "ms": None}

    t0 = time.monotonic()
    th = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    [t.start() for t in th]
    [t.join() for t in th]
    contest_ms = round((time.monotonic() - t0) * 1000, 1)
    wins = [i for i, r in enumerate(results) if r["class"] == "ok"]
    refusals = [i for i, r in enumerate(results) if r["class"] in ("precondition", "concurrency")]
    others = [i for i in range(n) if i not in wins and i not in refusals]
    row = {"round": rnd, "participants": owners,
           "initial": {"state": init["state"], "etag": init["etag"]},
           "condition": "If-None-Match: *" if "IfNoneMatch" in cond else "If-Match: <released ETag>",
           "etag_used": cond.get("IfMatch"),
           "attempts": [{"participant": owners[i], "status": r["status"], "code": r["code"], "class": r["class"],
                         "attribution": r["attribution"], "etag": r["etag"], "ms": r["ms"]}
                        for i, r in enumerate(results)],
           "wins": len(wins), "refusals": len(refusals), "contest_ms": contest_ms, "pass": False}
    print(f"race {rnd:2} wins={len(wins)} refusals={len(refusals)} "
          f"codes={[(a['status'], a['code'] or 'ok') for a in row['attempts']]} {contest_ms} ms")
    if len(wins) > 1:
        g.rows.append(row)
        raise Critical(f"race round {rnd}: {len(wins)} participants acquired")
    if others or len(wins) != 1:
        g.rows.append(row)
        kinds = sorted({results[i]["class"] for i in others}) or ["no winner"]
        raise Stop(f"race round {rnd}: outcome outside the protocol ({', '.join(kinds)})")
    w = wins[0]
    held = read_state(g, key)
    row["after_contest"] = {"state": held["state"], "owner": held["owner"], "etag": held["etag"]}
    if held["state"] != "held" or held["owner"] != owners[w] or held["etag"] != results[w]["etag"]:
        g.rows.append(row)
        raise Stop(f"race round {rnd}: the stored object is not the winner's write: {row['after_contest']}")
    rel = g.call("put_object", key, client=clients[w], Body=body(dep, "released", rnd, owners[w]),
                 IfMatch=results[w]["etag"])
    row["release"] = {"by": owners[w], "status": rel["status"], "code": rel["code"], "class": rel["class"],
                      "etag": rel["etag"], "ms": rel["ms"]}
    if rel["class"] != "ok":
        g.rows.append(row)
        raise Stop(f"race round {rnd}: the winner's release failed: {row['release']}")
    fin = read_state(g, key)
    row["final"] = {"state": fin["state"], "owner": fin["owner"], "etag": fin["etag"], "version": fin["version"]}
    if fin["state"] != "released" or fin["etag"] != rel["etag"]:
        g.rows.append(row)
        raise Stop(f"race round {rnd}: final state {row['final']} is not the release")
    row.update(winner=owners[w], round_ms=round((time.monotonic() - t_round) * 1000, 1), **{"pass": True})
    g.rows.append(row)
    return row


def rounds(g: Guarded, key: str, dep: str) -> dict:
    clients = [g.client() for _ in range(2)]
    expected = {"state": "absent", "etag": None}
    for rnd in range(1, ROUNDS + 1):
        row = contest(g, clients, key, dep, rnd, expected)
        expected = {"state": "released", "etag": row["final"]["etag"]}
    return expected


def check_identity(session, profile: str, expect_account: str | None) -> tuple[str, dict]:
    OPS["sts:GetCallerIdentity"] += 1
    ident = session.client("sts", region_name="us-east-1").get_caller_identity()
    if profile:
        cfg = session._session.get_scoped_config()
        expect, role = cfg.get("sso_account_id"), cfg.get("sso_role_name", "")
        sso = bool(role) and ident["Arn"].split(":assumed-role/")[-1].startswith(f"AWSReservedSSO_{role}_")
    else:  # offline rehearsal
        expect, sso = expect_account, True
    if not expect or ident["Account"] != expect:
        raise Stop("the caller's account is not the account of the authorized profile")
    if not sso:
        raise Stop("the caller is not the SSO role of the authorized profile")
    if session.region_name != "us-east-1":
        raise Stop("the session region is not us-east-1")
    return ident["Account"], {"account_matches_profile": True, "sso_role_matches_profile": bool(profile),
                              "profile": profile or "(rehearsal)", "region": session.region_name}


def resume(args, session, report: dict) -> None:
    prior_raw = Path(args.prior_report).read_bytes()
    prior = json.loads(prior_raw)
    dep = f"a1-validation-{DATE}-{args.token}"
    race_dep = f"{dep}-race"
    key, race_key = L.key_for(dep), L.key_for(race_dep)
    if args.token not in RESUME_TOKENS or prior.get("token") != args.token or prior.get("keys") != [key, race_key]:
        raise Stop("the prior report is not the authorized first run of this token")
    if not str(prior.get("stopped", "")).startswith("step 6 ") or max(
            s.get("step", 0) for s in prior["steps"] if "step" in s) != 6:
        raise Stop("the prior run did not stop at step 6: no resumption point 7")
    pv = prior["versions"][key]["versions"]
    if len(pv) != 2 or prior["versions"][race_key]["versions"] or prior["versions"][key]["delete_markers"]:
        raise Stop("the prior report does not describe two versions of the main key and no race key")
    latest, older = (pv[0], pv[1]) if pv[0]["latest"] else (pv[1], pv[0])
    report["resume"] = {"from_step": args.resume_from, "prior_report_sha256": hashlib.sha256(prior_raw).hexdigest(),
                        "prior_stopped": prior["stopped"], "prior_finished": prior.get("finished"),
                        "expected_main_key": {"latest": latest, "older": older}}
    report["keys"] = [key, race_key]

    account, report["identity"] = check_identity(session, args.profile, args.expect_account)
    g = Guarded(session, args.bucket, {key, race_key}, owner=account)
    g.rows = report["rounds"]
    report["_g"] = g
    # pre-checks (read-only)
    canon = g.policy_sha256()
    if canon != args.policy_sha256:
        raise Stop("bucket policy differs from the applied one")
    report["policy_sha256_before"] = canon
    OPS["get_bucket_versioning"] += 1
    if g.c.get_bucket_versioning(Bucket=args.bucket).get("Status") != "Enabled":
        raise Stop("versioning is not enabled")
    before = g.leases()
    if before != [key]:
        raise Stop(f"leases/ holds {len(before)} object(s), expected only the first run's key")
    report["leases_before"] = before
    v = g.versions(key)
    got = sorted((x["id"], x["etag"], x["latest"], x["size"]) for x in v["versions"])
    want = sorted((x["id"], x["etag"], x["latest"], x["size"]) for x in (latest, older))
    if got != want or v["delete_markers"]:
        raise Stop("the main key's versions differ from the first run's")
    rv = g.versions(race_key)
    if rv["versions"] or rv["delete_markers"]:
        raise Stop("the race key exists or has a delete marker: written by another process")
    records = {}
    for label, ver in (("latest", latest), ("older", older)):
        r = g.call("get_object", key, VersionId=ver["id"])
        if r["class"] != "ok" or r["etag"] != ver["etag"]:
            raise Stop(f"the {label} version cannot be read or has another ETag")
        data = r["response"]["Body"].read()
        if hashlib.md5(data, usedforsecurity=False).hexdigest() != ver["etag"].strip('"'):
            raise Stop(f"the {label} version's body does not match its ETag")
        records[label] = json.loads(data)
    rec, owner = records["latest"], f"a1a-{args.token}"
    h = rec.get("holder") or {}
    if (rec.get("schema"), rec.get("deployment_id"), rec.get("status"), rec.get("generation")) != (L.SCHEMA, dep, "held", 1) \
            or (h.get("kind"), h.get("run_id"), h.get("owner_id")) != ("breakglass", "a1a", owner) \
            or [e.get("event") for e in rec.get("history", [])] != ["acquired", "heartbeat"]:
        raise Stop("the main key's content is not the first run's lease (owner, generation or history)")
    report["precheck"] = {"main_key": "two versions; IDs, ETags, sizes and body MD5 match the first run; holder, "
                                      "generation 1 and history acquired+heartbeat match",
                          "race_key": "absent: no versions, no delete markers",
                          "lease_expires_at": rec.get("expires_at"), "expiry_used_for_takeover": False}
    print("pre-checks passed: identity, policy, versioning, main key = first run's object, race key absent")

    # 7. If-None-Match other than * (revised criterion)
    refusal_step(7, "write with If-None-Match: <current ETag>",
                 g.call("put_object", key, Body=body(dep, "held", 99, "inm"), IfNoneMatch=latest["etag"]))
    same = g.call("head_object", key)
    if same["class"] != "ok" or same["etag"] != latest["etag"] or same["version"] != latest["id"]:
        raise Critical("the main key changed after step 7")

    # 8. ten independent contests on the race key
    race_final = rounds(g, race_key, race_dep)

    # 9. logical release of the main key by the same holder, after proving it unchanged
    store = RecordingStore(g)
    holder = L.Holder("breakglass", "a1a", 900, owner_id=owner)
    lease = L.Lease.adopt(store, {"deployment_id": dep, "owner_id": owner, "generation": 1}, holder,
                          ttl_s=600, safety_s=60)
    if lease._etag != latest["etag"]:
        raise Stop("the main key changed before the release")
    store.put_budget = 1
    lease.release("a1a-validation")
    m = read_state(g, key)
    step(9, "logical release of the main key (Lease.adopt + release, If-Match); reads back released",
         {"status": 200 if (m["state"], m["owner"], m["generation"]) == ("released", owner, 1) else 0, "code": "",
          "class": "ok", "etag": m["etag"], "version": m["version"], "ms": None}, 200, "ok")
    r = read_state(g, race_key)
    step(9, "race key reads back released (round 10's release)",
         {"status": 200 if r["state"] == "released" and r["etag"] == race_final["etag"] else 0, "code": "",
          "class": "ok", "etag": r["etag"], "version": r["version"], "ms": None}, 200, "ok")

    # 10. deletions refused (the first run's objects only)
    deletion_step(10, "DeleteObject on the main key", g.call("delete_object", key))
    deletion_step(10, "DeleteObjectVersion on the main key's first version",
                  g.call("delete_object", key, VersionId=older["id"]))
    # 11. plain HTTP: not run
    LOG.append({"step": 11, "name": "plain HTTP", "pass": None, "status": None,
                "note": "not run (owner decision): configured; shown in the simulator (B8); not validated by a "
                        "real request at A1a"})
    print("step 11 SKIP plain HTTP (simulator evidence B8 only, by decision)")


def run_first(args, session, report: dict) -> None:
    """The first-run sequence with the revised criteria for steps 6 and 7 and the independent
    rounds. Kept for the protocol; the A1a first run itself executed the earlier version."""
    dep, race_dep = f"a1-validation-{DATE}-{args.token}", f"a1-validation-{DATE}-{args.token}-race"
    key, race_key = L.key_for(dep), L.key_for(race_dep)
    g = Guarded(session, args.bucket, {key, race_key})
    g.rows = report["rounds"]
    report["_g"], report["keys"] = g, [key, race_key]
    canon = g.policy_sha256()
    if canon != args.policy_sha256:
        raise Stop("bucket policy differs from the applied one")
    OPS["get_bucket_versioning"] += 1
    if g.c.get_bucket_versioning(Bucket=args.bucket).get("Status") != "Enabled":
        raise Stop("versioning is not enabled")
    if g.leases():
        raise Stop("objects already under leases/")
    for k in (key, race_key):
        if g.call("head_object", k)["status"] != 404:
            raise Stop("a test key already exists")
    report["policy_sha256_before"] = canon

    store = RecordingStore(g)
    holder = L.Holder("breakglass", "a1a", 900, owner_id=f"a1a-{args.token}")
    lease = L.Lease(store, dep, holder, ttl_s=600, safety_s=60)
    rec = lease.acquire()
    first = g.call("head_object", key)
    step(1, "acquire with If-None-Match: * (pdr_lifecycle.lease); object present", first, 200, "ok")
    etag1, ver1 = first["etag"], first["version"]
    LOG[-1].update(generation=rec.get("generation"))
    step(2, "second If-None-Match: * on the existing key",
         g.call("put_object", key, Body=body(dep, "held", 99, "intruder"), IfNoneMatch="*"), 412, "precondition")
    lease.renew()
    cur = g.call("head_object", key)
    step(3, "renew with If-Match: <ETag> (pdr_lifecycle.lease); object present", cur, 200, "ok")
    if cur["etag"] == etag1:
        raise Stop("renewal did not change the ETag")
    step(4, "write with the stale ETag of step 1",
         g.call("put_object", key, Body=body(dep, "held", 99, "stale"), IfMatch=etag1), 412, "precondition")
    step(5, "write without a condition", g.call("put_object", key, Body=body(dep, "held", 99, "plain")), 403,
         "authorization")
    refusal_step(6, "write with If-Match: *",
                 g.call("put_object", key, Body=body(dep, "held", 99, "star"), IfMatch="*"))
    refusal_step(7, "write with If-None-Match: <etag>",
                 g.call("put_object", key, Body=body(dep, "held", 99, "inm"), IfNoneMatch=cur["etag"]))
    rounds(g, race_key, race_dep)
    lease.release("a1a-validation")
    m = read_state(g, key)
    step(9, "logical release (pdr_lifecycle.lease); object reads back as released",
         {"status": 200 if m["state"] == "released" else 0, "code": "", "class": "ok", "etag": m["etag"]}, 200, "ok")
    deletion_step(10, "DeleteObject on the key", g.call("delete_object", key))
    deletion_step(10, "DeleteObjectVersion on the version of step 1", g.call("delete_object", key, VersionId=ver1))
    LOG.append({"step": 11, "name": "plain HTTP", "pass": None, "status": None,
                "note": "not run: a signed request over HTTP would expose the signature and the session token"})


def readback(g: Guarded, keys: list[str], report: dict) -> None:
    versions = {k: g.versions(k) for k in keys}
    after = g.leases()
    report.update(versions=versions, leases_after=after, other_leases_after=sorted(set(after) - set(keys)),
                  policy_sha256_after=g.policy_sha256(),
                  bytes_stored=sum(x["size"] for k in versions for x in versions[k]["versions"]))
    print(f"step 12 read-back: {[(k[-15:], len(v['versions']), len(v['delete_markers'])) for k, v in versions.items()]}")


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--bucket", required=True)
    a.add_argument("--policy-sha256", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--token", default=secrets.token_hex(4))
    a.add_argument("--profile", default="pessoal", help="empty: environment credentials (offline rehearsal only)")
    a.add_argument("--resume-from", type=int, choices=[7])
    a.add_argument("--prior-report")
    a.add_argument("--expect-account", help="offline rehearsal only (with an empty --profile)")
    args = a.parse_args()
    if not re.fullmatch(r"[0-9a-f]{8}", args.token):
        raise SystemExit("token must be 8 hex characters")
    if bool(args.resume_from) != bool(args.prior_report):
        raise SystemExit("--resume-from and --prior-report go together")
    if args.expect_account and args.profile:
        raise SystemExit("--expect-account is for offline rehearsals (empty --profile) only")
    if Path(args.out).exists():
        raise SystemExit("--out exists: earlier results are never overwritten")
    session = boto3.Session(profile_name=args.profile or None, region_name="us-east-1")
    report = {"token": args.token, "mode": "resume" if args.resume_from else "first", "started": now(),
              "steps": LOG, "rounds": []}
    stopped, critical = None, False
    try:
        (resume if args.resume_from else run_first)(args, session, report)
    except Critical as exc:
        stopped, critical = str(exc), True
        print(f"STOPPED (CRITICAL): {stopped}")
    except Stop as exc:
        stopped = str(exc)
        print(f"STOPPED: {stopped}")
    except L.LeaseError as exc:
        stopped = f"lease protocol: {type(exc).__name__}: {exc}"
        print(f"STOPPED: {stopped}")
    except (ClientError, BotoCoreError) as exc:
        s, code, cls, _ = classify(exc)
        stopped = f"AWS call outside a step: {s} {code} ({cls})"
        print(f"STOPPED: {stopped}")
    finally:
        g = report.pop("_g", None)
        if g is not None:  # 12. read-back (always, also after a stop)
            try:
                readback(g, report["keys"], report)
            except (ClientError, BotoCoreError) as exc:
                s, code, cls, _ = classify(exc)
                report["readback_error"] = f"{s} {code} ({cls})"
                print(f"read-back failed: {report['readback_error']}")
        report.update(stopped=stopped, critical=critical, finished=now(), operations=dict(OPS))
        Path(args.out).write_text(json.dumps(report, indent=1, default=str).replace(args.bucket, "<state-bucket>"))
        print(f"operations: {dict(OPS)}")
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
