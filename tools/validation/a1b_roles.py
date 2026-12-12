#!/usr/bin/env python3
"""A1b: the GitHub roles against the W4 bucket policy and the lease protocol (option B, D-85).

Runs inside `campaign.yml` in mode `a1b-validation`, one job per role, each in the environment
its role trusts. Never run by hand against AWS: the operator's session is A1a.

Usage:
  a1b_roles.py plan --out FILE [--token HEX]       (preflight: no AWS; reads ACCOUNT, GITHUB_OUTPUT)
  a1b_roles.py role --role deploy|cleanup|run|audit --plan FILE --out FILE
                    [--salt HEX] [--bucket-hmac HEX]  (one job per role; reads ACCOUNT_SHA256)

Scope. Only the keys of the plan: `leases/a1b-validation-<YYYYMMDD>-<token>-<role>.json` for
deploy, cleanup and run. Every S3 call goes through the guard, which refuses any other key. No
SDK retries. The first unexpected outcome stops the role. A key name is never a deployment ID
(`<profile>-<MMDDHHMM>-<token>`) and is never in the registry, so no code reads it as a lease of
a deployment.

Identity. The caller's account must hash to `account_sha256`, which the preflight computes from
the `PDR_ACCOUNT_ID` secret and hands over as a job output only: a hash of a 12-digit number can be
reversed by enumeration, so it is never in the plan artifact, a report or a log. The assumed role
must be `pdr-github-<role>`. The account, the ARN and the bucket name are never written: the
report goes through the repository's sanitizer in the workflow too.

The state bucket. deploy, cleanup and audit find it by listing (exactly one `pdr-tfstate-*`);
run cannot list buckets and reads the `PDR_STATE_BUCKET` secret. deploy publishes
HMAC-SHA256(salt, bucket) as a job output with a per-run salt (the pattern of `cleanup.yml`: job
outputs only, never an artifact or a log); run compares its secret against it, so a wrong secret
stops the run without revealing either name.

Expectations are hypotheses from the deployed policies (level M): each is checked, never assumed.
Steps 6 and 7 follow D-84: 403 refused (W4 shown only when S3 names a resource-based policy), 501
refused by S3 (W4 not shown), 2xx critical, anything else stops.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import a1a_lease as A  # classify, steps, the guarded client

L = A.L
ROLES = ("deploy", "cleanup", "run", "audit")
WRITERS = ("deploy", "cleanup", "run")  # roles with a key of their own (run's is never created)
KEY_RE = re.compile(r"^leases/a1b-validation-(\d{8})-([0-9a-f]{8})-(deploy|cleanup|run)\.json$")
STATE_PREFIX = "pdr-tfstate-"


def keys_for(date: str, token: str) -> dict[str, str]:
    return {r: L.key_for(f"a1b-validation-{date}-{token}-{r}") for r in WRITERS}


def account_sha256(account: str) -> str:
    return hashlib.sha256(account.encode()).hexdigest()


def bucket_hmac(salt: str, bucket: str) -> str:
    return hmac.new(bytes.fromhex(salt), bucket.encode(), hashlib.sha256).hexdigest()


class Guarded(A.Guarded):
    def guard(self, key: str) -> str:
        if key not in self.keys or not KEY_RE.match(key):
            raise A.Stop(f"refused: key outside the A1b scope ({key[:40]}...)")
        return key


def make_plan(token: str, account: str, today: dt.date) -> dict:
    if not re.fullmatch(r"[0-9a-f]{8}", token):
        raise A.Stop("token must be 8 hex characters")
    if not re.fullmatch(r"\d{12}", account or ""):
        raise A.Stop("PDR_ACCOUNT_ID is not a 12-digit account ID")
    date = today.strftime("%Y%m%d")
    return {"schema": 1, "date": date, "token": token, "keys": keys_for(date, token)}


def check_plan(plan: dict) -> dict[str, str]:
    keys = keys_for(plan["date"], plan["token"])
    if plan.get("keys") != keys or not all(KEY_RE.match(k) for k in keys.values()):
        raise A.Stop("the plan's keys are not the keys of its date and token")
    return keys


def check_identity(session, role: str, expected_sha256: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256 or ""):
        raise A.Stop("ACCOUNT_SHA256 (the preflight's job output) is missing")
    A.OPS["sts:GetCallerIdentity"] += 1
    ident = session.client("sts", region_name="us-east-1").get_caller_identity()
    if not hmac.compare_digest(account_sha256(ident["Account"]), expected_sha256):
        raise A.Stop("the caller's account is not the account of PDR_ACCOUNT_ID")
    assumed = ident["Arn"].split(":assumed-role/")
    if len(assumed) != 2 or assumed[1].split("/")[0] != f"pdr-github-{role}":
        raise A.Stop(f"the caller is not the role pdr-github-{role}")
    return ident["Account"]


def publish_bucket_hmac(salt: str, bucket: str) -> None:
    """deploy only: the HMAC for run's check, as a job output (never an artifact or a log)."""
    out = os.environ.get("GITHUB_OUTPUT")
    if not re.fullmatch(r"[0-9a-f]{64}", salt or "") or not out:
        raise A.Stop("deploy needs the per-run salt and GITHUB_OUTPUT to hand the bucket check to run")
    with open(out, "a") as f:
        f.write(f"bucket_hmac={bucket_hmac(salt, bucket)}\n")


def find_bucket(session, account: str) -> str:
    A.OPS["list_buckets"] += 1
    names = [b["Name"] for b in session.client("s3").list_buckets().get("Buckets", [])
             if b["Name"].startswith(STATE_PREFIX)]
    if len(names) != 1:
        raise A.Stop(f"expected exactly one {STATE_PREFIX}* bucket, found {len(names)}")
    return names[0]


def lease_steps(g: Guarded, key: str, role: str, token: str, report: dict) -> None:
    """Steps 1 to 10 of the A1 protocol on the role's own key, with the role's credentials."""
    dep = key[len("leases/"):-len(".json")]
    store = A.RecordingStore(g)
    owner = f"a1b-{role}-{token}"
    lease = L.Lease(store, dep, L.Holder("breakglass", "a1b", 900, owner_id=owner), ttl_s=600, safety_s=60)
    head = g.call("head_object", key)
    if head["status"] != 404:
        raise A.Stop(f"{role}: the key exists before the run")
    lease.acquire()
    first = g.call("head_object", key)
    A.step(1, f"{role}: acquire with If-None-Match: * (pdr_lifecycle.lease)", first, 200, "ok")
    etag1, ver1 = first["etag"], first["version"]
    A.step(2, f"{role}: a second If-None-Match: *", g.call("put_object", key, Body=A.body(dep, "held", 99, "x"),
                                                         IfNoneMatch="*"), 412, "precondition")
    lease.renew()
    cur = g.call("head_object", key)
    A.step(3, f"{role}: renew with If-Match (pdr_lifecycle.lease)", cur, 200, "ok")
    if cur["etag"] == etag1:
        raise A.Stop("renewal did not change the ETag")
    A.step(4, f"{role}: the stale ETag", g.call("put_object", key, Body=A.body(dep, "held", 99, "x"), IfMatch=etag1),
           412, "precondition")
    row = A.step(5, f"{role}: no condition", g.call("put_object", key, Body=A.body(dep, "held", 99, "x")), 403,
                 "authorization")
    row["shows"] = A.shown_by({"attribution": row["attribution"]})
    A.refusal_step(6, f"{role}: If-Match: *", g.call("put_object", key, Body=A.body(dep, "held", 99, "x"), IfMatch="*"))
    A.refusal_step(7, f"{role}: If-None-Match: <ETag>", g.call("put_object", key, Body=A.body(dep, "held", 99, "x"),
                                                              IfNoneMatch=cur["etag"]))
    same = g.call("head_object", key)
    if same["etag"] != cur["etag"]:
        raise A.Critical(f"{role}: the key changed after steps 5 to 7")
    store.put_budget = 1
    lease.release("a1b-validation")
    m = A.read_state(g, key)
    A.step(9, f"{role}: release (pdr_lifecycle.lease); reads back released",
           {"status": 200 if (m["state"], m["owner"]) == ("released", owner) else 0, "code": "", "class": "ok",
            "etag": m["etag"], "version": m["version"], "ms": None}, 200, "ok")
    A.deletion_step(10, f"{role}: DeleteObject", g.call("delete_object", key))
    A.deletion_step(10, f"{role}: DeleteObjectVersion on the first version", g.call("delete_object", key, VersionId=ver1))
    report["final"][key] = {"state": m["state"], "etag": m["etag"], "version": m["version"],
                            "first_version": ver1}


def run_role(args) -> int:
    plan = json.loads(Path(args.plan).read_text())
    report = {"role": args.role, "token": plan.get("token"), "date": plan.get("date"), "started": A.now(),
              "steps": A.LOG, "final": {}}
    session = boto3.Session(region_name="us-east-1")
    stopped, critical, bucket = None, False, None
    try:
        keys = check_plan(plan)
        account = check_identity(session, args.role, os.environ.get("ACCOUNT_SHA256", ""))
        report["identity"] = {"account_matches_plan": True, "role": f"pdr-github-{args.role}"}
        if args.role == "run":
            bucket = os.environ.get("STATE_BUCKET", "")
            if not bucket.startswith(STATE_PREFIX):
                raise A.Stop("PDR_STATE_BUCKET is missing or not a state bucket name")
            if not (args.salt and args.bucket_hmac) or not hmac.compare_digest(bucket_hmac(args.salt, bucket),
                                                                              args.bucket_hmac):
                raise A.Stop("PDR_STATE_BUCKET is not the bucket deploy found")
            report["state_bucket"] = "the secret matches the bucket deploy found (HMAC)"
        else:
            bucket = find_bucket(session, account)
            report["state_bucket"] = "found by listing: exactly one"
            if args.role == "deploy":
                publish_bucket_hmac(args.salt, bucket)
        g = Guarded(session, bucket, set(keys.values()), owner=account)
        if args.role in ("deploy", "cleanup"):
            lease_steps(g, keys[args.role], args.role, plan["token"], report)
        if args.role == "cleanup":
            # Cross-role: a released lease of another holder is taken with If-Match, then released.
            dkey = keys["deploy"]
            dep = dkey[len("leases/"):-len(".json")]
            before = A.read_state(g, dkey)
            if before["state"] != "released":
                raise A.Stop("deploy's key is not released: deploy did not finish")
            store = A.RecordingStore(g)
            owner = f"a1b-cleanup-{plan['token']}"
            lease = L.Lease(store, dep, L.Holder("cleanup", "a1b", 900, owner_id=owner), ttl_s=600, safety_s=60)
            store.put_budget = 1
            rec = lease.acquire(attempts=1)
            A.step(11, "cleanup: acquire deploy's released lease (If-Match, pdr_lifecycle.lease)",
                   {"status": 200 if rec.get("generation") == 2 else 0, "code": "", "class": "ok", "etag": lease._etag,
                    "version": None, "ms": None}, 200, "ok")
            store.put_budget = 1
            lease.release("a1b-validation")
            m = A.read_state(g, dkey)
            A.step(11, "cleanup: release deploy's key; reads back released, generation 2",
                   {"status": 200 if (m["state"], m["owner"], m["generation"]) == ("released", owner, 2) else 0,
                    "code": "", "class": "ok", "etag": m["etag"], "version": m["version"], "ms": None}, 200, "ok")
            report["final"][dkey] = {"state": m["state"], "etag": m["etag"], "version": m["version"]}
        if args.role == "run":
            # A-80 is deferred: the run role has no lease access at all.
            dkey, rkey = keys["deploy"], keys["run"]
            A.step(12, "run: GetObject on a lease (no lease access, A-80)", g.call("get_object", dkey), 403,
                   "authorization")
            A.step(12, "run: create its own lease with If-None-Match: *",
                   g.call("put_object", rkey, Body=A.body(rkey[7:-5], "held", 1, "run"), IfNoneMatch="*"), 403,
                   "authorization")
            A.step(12, "run: renew another lease with If-Match",
                   g.call("put_object", dkey, Body=A.body(dkey[7:-5], "held", 9, "run"),
                          IfMatch='"00000000000000000000000000000000"'), 403, "authorization")
            A.deletion_step(12, "run: DeleteObject on a lease", g.call("delete_object", dkey))
        if args.role == "audit":
            dkey = keys["deploy"]
            r = g.call("get_object", dkey)
            A.step(13, "audit: GetObject on a lease (read only)", r, 200, "ok")
            rec = json.loads(r["response"]["Body"].read())
            if (rec.get("status"), rec.get("generation")) != ("released", 2):
                raise A.Stop("audit: deploy's key is not released at generation 2")
            A.step(13, "audit: write with If-Match on the current ETag",
                   g.call("put_object", dkey, Body=A.body(dkey[7:-5], "held", 9, "audit"), IfMatch=r["etag"]), 403,
                   "authorization")
            A.deletion_step(13, "audit: DeleteObject on a lease", g.call("delete_object", dkey))
            report["final"][dkey] = {"state": rec.get("status"), "etag": r["etag"]}
    except A.Critical as exc:
        stopped, critical = str(exc), True
    except A.Stop as exc:
        stopped = str(exc)
    except L.LeaseError as exc:
        stopped = f"lease protocol: {type(exc).__name__}: {exc}"
    except (ClientError, BotoCoreError) as exc:
        s, code, cls, _ = A.classify(exc)
        stopped = f"AWS call outside a step: {s} {code} ({cls})"
    report.update(stopped=stopped, critical=critical, finished=A.now(), operations=dict(A.OPS))
    text = json.dumps(report, indent=1, default=str)
    if bucket:
        text = text.replace(bucket, "<state-bucket>")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text)
    print(f"{args.role}: {'STOPPED' + (' (CRITICAL)' if critical else '') + ': ' + stopped if stopped else 'done'}")
    print(f"operations: {dict(A.OPS)}")
    return 1 if stopped else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out", required=True)
    p.add_argument("--token", default=secrets.token_hex(4))
    r = sub.add_parser("role")
    r.add_argument("--role", required=True, choices=ROLES)
    r.add_argument("--plan", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--salt", default="")
    r.add_argument("--bucket-hmac", default="")
    args = ap.parse_args()
    if args.cmd == "plan":
        account = os.environ.get("ACCOUNT", "")
        try:
            plan = make_plan(args.token, account, dt.datetime.now(dt.UTC).date())
        except A.Stop as exc:
            print(f"refused: {exc}")
            return 2
        out = os.environ.get("GITHUB_OUTPUT")
        if not out:
            print("refused: GITHUB_OUTPUT is needed to hand the account hash to the role jobs")
            return 2
        with open(out, "a") as f:  # job output only: never in the plan artifact or a log
            f.write(f"account_sha256={account_sha256(account)}\n")
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(plan, indent=1))
        print(f"plan: token {plan['token']}, keys {sorted(plan['keys'].values())}")
        return 0
    return run_role(args)


if __name__ == "__main__":
    sys.exit(main())
