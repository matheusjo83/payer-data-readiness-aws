#!/usr/bin/env python3
"""A1b: the GitHub roles against the W4 bucket policy and the lease protocol (option B, D-85).

Runs only inside the validation-only workflow infra/github/validation/campaign.yml (once it is
activated as .github/workflows/campaign.yml), one job per role, each in the environment its role
trusts. Never run by hand against AWS: the operator's session is A1a.

Usage:
  a1b_roles.py plan --out FILE [--token HEX]                              (no AWS call)
  a1b_roles.py role --role deploy|cleanup|run|audit --plan FILE --out FILE   (reads PDR_ROLE_ARN)

Scope. Only the keys of the plan: `leases/a1b-validation-<YYYYMMDD>-<token>-<role>.json` for
deploy, cleanup and run (run's is never created). Every S3 call goes through the guard, which
refuses any other key. No SDK retries. The first unexpected outcome stops the role. A key name is
never a deployment ID (`<profile>-<MMDDHHMM>-<token>`) and is never in the registry.

Where it may run. A role job refuses to start unless GITHUB_REF is refs/heads/main and
GITHUB_WORKFLOW_REF is .github/workflows/campaign.yml on main: the workflow's `if:` is not the
only check, and the role's trust checks the same claims again.

Identifiers. Nothing identifying crosses jobs: the plan artifact holds a token and key names
only. No hash of the account or of the bucket name is computed or published (a hash of a
12-digit number, or of a name with a known prefix, can be reversed by enumeration). Each job
checks its own identity locally:
- the assumed role is `pdr-github-<role>`, path `/pdr/`, and the caller's account is the account
  of the role ARN secret the job was given (`PDR_ROLE_ARN`, masked by GitHub);
- deploy, cleanup and audit find the state bucket by listing (exactly one `pdr-tfstate-*`) and
  pass the caller's account as the expected bucket owner on every S3 call;
- run cannot list buckets and reads `PDR_STATE_BUCKET`. Its first call is HeadObject on
  `registry/deployments.json`, the one object its policy lets it read (`RegistryRead`, on
  `pdr-tfstate-*` only), with the caller's account as expected bucket owner. Only 200 passes:
  the bucket exists, belongs to the caller's account and matches `pdr-tfstate-*`. With
  "exactly one pdr-tfstate-* bucket in the account" (deploy), that is the same bucket, shown
  without sharing its name. Anything else stops the job before any lease call.
The account, ARNs, the bucket name, AWS error messages and tracebacks are never printed or
written: `safe()` scrubs every text that leaves the script, and the workflow sanitizes the report
again before upload.

Expectations are hypotheses from the deployed policies (level M): each is checked, never assumed.
Steps 6 and 7 follow D-84: 403 refused (W4 shown only when S3 names a resource-based policy), 501
refused by S3 (W4 not shown), 2xx critical, anything else stops.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import secrets
import sys
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import a1a_lease as A  # classify, steps, the guarded client

L = A.L
ROLES = ("deploy", "cleanup", "run", "audit")
WRITERS = ("deploy", "cleanup", "run")  # roles with a key of their own (run's is never created)
KEY_RE = re.compile(r"^leases/a1b-validation-(\d{8})-([0-9a-f]{8})-(deploy|cleanup|run)\.json$")
STATE_PREFIX = "pdr-tfstate-"
MAIN = "refs/heads/main"
WORKFLOW_SUFFIX = "/.github/workflows/campaign.yml@refs/heads/main"
NO_RETRY = Config(retries={"total_max_attempts": 1})  # every client: one attempt, no SDK retry
REGISTRY_KEY = "registry/deployments.json"  # read only, by the run role's bucket check
ROLE_ARN = re.compile("^arn:aws:iam::" + r"(\d{12}):role/pdr/(pdr-github-(?:deploy|cleanup|run|audit))$")
SCRUB = (re.compile(r"arn:aws[\w-]*:[^\s\"',)]*"), re.compile(r"\b\d{12}\b"),
         re.compile(r"\bpdr-tfstate-[a-z0-9-]+"), re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"))


def safe(text: str, *extra: str) -> str:
    """No ARN, account ID, state bucket name, access key ID, or given value survives."""
    for value in extra:
        if value:
            text = text.replace(value, "<redacted>")
    for rx in SCRUB:
        text = rx.sub("<redacted>", text)
    return text


def keys_for(date: str, token: str) -> dict[str, str]:
    return {r: L.key_for(f"a1b-validation-{date}-{token}-{r}") for r in WRITERS}


class Guarded(A.Guarded):
    def guard(self, key: str) -> str:
        if key not in self.keys or not KEY_RE.match(key):
            raise A.Stop("refused: key outside the A1b scope")
        return key

    def head_registry(self) -> dict:
        """The only call outside the lease keys: a HeadObject (read only) on the registry."""
        A.OPS["head_object"] += 1
        try:
            r = self.c.head_object(Bucket=self.bucket, Key=REGISTRY_KEY)
            return {"status": r["ResponseMetadata"]["HTTPStatusCode"], "code": "", "class": "ok", "attribution": "",
                    "etag": None, "version": None, "ms": None}
        except (ClientError, BotoCoreError) as exc:
            s, code, cls, attr = A.classify(exc)
            return {"status": s, "code": code, "class": cls, "attribution": attr, "etag": None, "version": None,
                    "ms": None}


def make_plan(token: str, today: dt.date) -> dict:
    if not re.fullmatch(r"[0-9a-f]{8}", token):
        raise A.Stop("token must be 8 hex characters")
    date = today.strftime("%Y%m%d")
    return {"schema": 1, "date": date, "token": token, "keys": keys_for(date, token)}


def check_plan(plan: dict) -> dict[str, str]:
    keys = keys_for(str(plan.get("date")), str(plan.get("token")))
    if plan.get("keys") != keys or not all(KEY_RE.match(k) for k in keys.values()):
        raise A.Stop("the plan's keys are not the keys of its date and token")
    return keys


def check_where(env: dict) -> None:
    if env.get("GITHUB_REF") != MAIN:
        raise A.Stop("A1b runs only from main")
    if not str(env.get("GITHUB_WORKFLOW_REF", "")).endswith(WORKFLOW_SUFFIX):
        raise A.Stop("A1b runs only from .github/workflows/campaign.yml on main")


def check_identity(session, role: str, role_arn: str) -> str:
    m = ROLE_ARN.match(role_arn or "")
    if not m or m.group(2) != f"pdr-github-{role}":
        raise A.Stop(f"PDR_ROLE_ARN is not the ARN of pdr-github-{role} under /pdr/")
    A.OPS["sts:GetCallerIdentity"] += 1
    ident = session.client("sts", region_name="us-east-1", config=NO_RETRY).get_caller_identity()
    assumed = ident["Arn"].split(":assumed-role/")
    if len(assumed) != 2 or assumed[1].split("/")[0] != f"pdr-github-{role}":
        raise A.Stop(f"the caller is not the role pdr-github-{role}")
    if ident["Account"] != m.group(1):
        raise A.Stop("the caller's account is not the account of PDR_ROLE_ARN")
    return ident["Account"]


def find_bucket(session) -> str:
    A.OPS["list_buckets"] += 1
    names = [b["Name"] for b in session.client("s3", config=NO_RETRY).list_buckets().get("Buckets", [])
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
    if g.call("head_object", key)["status"] != 404:
        raise A.Stop(f"{role}: the key exists before the run")
    store.put_budget = 1
    lease.acquire(attempts=1)
    first = g.call("head_object", key)
    A.step(1, f"{role}: acquire with If-None-Match: * (pdr_lifecycle.lease)", first, 200, "ok")
    etag1, ver1 = first["etag"], first["version"]
    A.step(2, f"{role}: a second If-None-Match: *", g.call("put_object", key, Body=A.body(dep, "held", 99, "x"),
                                                         IfNoneMatch="*"), 412, "precondition")
    store.put_budget = 1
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
    if g.call("head_object", key)["etag"] != cur["etag"]:
        raise A.Critical(f"{role}: the key changed after steps 5 to 7")
    store.put_budget = 1
    lease.release("a1b-validation")
    m = A.read_state(g, key)
    A.step(9, f"{role}: release (pdr_lifecycle.lease); reads back released",
           {"status": 200 if (m["state"], m["owner"]) == ("released", owner) else 0, "code": "", "class": "ok",
            "etag": m["etag"], "version": m["version"], "ms": None}, 200, "ok")
    A.deletion_step(10, f"{role}: DeleteObject", g.call("delete_object", key))
    A.deletion_step(10, f"{role}: DeleteObjectVersion on the first version", g.call("delete_object", key, VersionId=ver1))
    report["final"][key] = {"state": m["state"], "etag": m["etag"], "version": m["version"], "first_version": ver1}


def cleanup_takes_released(g: Guarded, keys: dict, token: str, report: dict) -> None:
    """Cross-role: a released lease of another holder is taken with If-Match, then released."""
    dkey = keys["deploy"]
    dep = dkey[len("leases/"):-len(".json")]
    if A.read_state(g, dkey)["state"] != "released":
        raise A.Stop("deploy's key is not released: deploy did not finish")
    store = A.RecordingStore(g)
    owner = f"a1b-cleanup-{token}"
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


def run_has_no_lease_access(g: Guarded, keys: dict, report: dict) -> None:
    """A-80 is deferred: the run role has no lease access at all."""
    dkey, rkey = keys["deploy"], keys["run"]
    reg = g.head_registry()
    if reg["status"] != 200:
        raise A.Stop(f"PDR_STATE_BUCKET not shown to be the account's state bucket "
                     f"(HeadObject on the registry: {reg['status']} {reg['code']})")
    report["state_bucket"] = "PDR_STATE_BUCKET: registry readable with the caller's account as expected owner"
    A.step(12, "run: GetObject on a lease (no lease access, A-80)", g.call("get_object", dkey), 403, "authorization")
    A.step(12, "run: create its own lease with If-None-Match: *",
           g.call("put_object", rkey, Body=A.body(rkey[7:-5], "held", 1, "run"), IfNoneMatch="*"), 403, "authorization")
    A.step(12, "run: renew another lease with If-Match",
           g.call("put_object", dkey, Body=A.body(dkey[7:-5], "held", 9, "run"), IfMatch='"00000000000000000000000000000000"'),
           403, "authorization")
    A.deletion_step(12, "run: DeleteObject on a lease", g.call("delete_object", dkey))


def audit_reads_only(g: Guarded, keys: dict, report: dict) -> None:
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


def run_role(args, env: dict) -> int:
    report = {"role": args.role, "started": A.now(), "steps": A.LOG, "final": {}}
    stopped, critical, bucket = None, False, ""
    role_arn = env.get("PDR_ROLE_ARN", "")
    try:
        check_where(env)
        plan = json.loads(Path(args.plan).read_text())
        keys = check_plan(plan)
        report.update(token=plan["token"], date=plan["date"])
        session = boto3.Session(region_name="us-east-1")
        account = check_identity(session, args.role, role_arn)
        report["identity"] = {"role": f"pdr-github-{args.role}", "account_matches_role_arn": True}
        if args.role == "run":
            bucket = env.get("STATE_BUCKET", "")
            if not bucket.startswith(STATE_PREFIX):
                raise A.Stop("PDR_STATE_BUCKET is missing or not a state bucket name")
        else:
            bucket = find_bucket(session)
            report["state_bucket"] = "found by listing: exactly one in the caller's account"
        g = Guarded(session, bucket, set(keys.values()), owner=account)
        if args.role in ("deploy", "cleanup"):
            lease_steps(g, keys[args.role], args.role, plan["token"], report)
        if args.role == "cleanup":
            cleanup_takes_released(g, keys, plan["token"], report)
        if args.role == "run":
            run_has_no_lease_access(g, keys, report)
        if args.role == "audit":
            audit_reads_only(g, keys, report)
    except A.Critical as exc:
        stopped, critical = str(exc), True
    except A.Stop as exc:
        stopped = str(exc)
    except L.LeaseError as exc:  # its message may quote an AWS error: only the type leaves
        stopped = f"lease protocol: {type(exc).__name__}"
    except (ClientError, BotoCoreError) as exc:
        s, code, cls, _ = A.classify(exc)
        stopped = f"AWS call outside a step: {s} {code} ({cls})"
    except Exception as exc:  # noqa: BLE001 - nothing (not even a traceback) may print an identifier
        stopped = f"unexpected error: {type(exc).__name__}"
    report.update(stopped=stopped, critical=critical, finished=A.now(), operations=dict(A.OPS))
    text = safe(json.dumps(report, indent=1, default=str), bucket, role_arn)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text)
    status = "done" if not stopped else "STOPPED" + (" (CRITICAL)" if critical else "") + ": " + stopped
    print(safe(f"{args.role}: {status}", bucket, role_arn))
    print(f"operations: {dict(A.OPS)}")
    return 1 if stopped else 0


def main(env: dict | None = None) -> int:
    env = dict(os.environ) if env is None else env
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out", required=True)
    p.add_argument("--token", default=secrets.token_hex(4))
    r = sub.add_parser("role")
    r.add_argument("--role", required=True, choices=ROLES)
    r.add_argument("--plan", required=True)
    r.add_argument("--out", required=True)
    args = ap.parse_args()
    if args.cmd == "plan":
        try:
            plan = make_plan(args.token, dt.datetime.now(dt.UTC).date())
        except A.Stop as exc:
            print(f"refused: {exc}")
            return 2
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(plan, indent=1))
        print(f"plan: token {plan['token']}, keys {sorted(plan['keys'].values())}")
        return 0
    return run_role(args, env)


if __name__ == "__main__":
    sys.exit(main())
