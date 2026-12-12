#!/usr/bin/env python3
"""Offline rehearsal of A1b (`a1b_roles.py`, the validation-only campaign.yml) against moto.

Usage: a1b_rehearsal.py --out DIR

Never touches AWS: moto intercepts every call in process; the credentials and config files point
at /dev/null. The four roles are real moto roles, assumed through moto's STS, so the script's
identity check sees `assumed-role/pdr-github-<role>/...`. moto evaluates neither IAM nor the
bucket policy, so each role's decisions on `leases/*` (from the deployed policies, level M) and
S3's 501 for the wildcard forms (A1a) are injected at the HTTP layer; an injected answer also
points the request at a missing bucket, so moto never applies it. The workflow is replayed in
order: plan, deploy, cleanup, run, audit, with the job environment GitHub would give (ref,
workflow ref, the role ARN secret). Nothing crosses jobs but the plan file. Every report, the plan
and everything printed are checked for the account, the bucket name and the role ARNs.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

ACCOUNT = "1" * 12  # the documented placeholder (as in tools/lifecycle/simulate.py)
for _name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
    os.environ[_name] = "testing"  # moto's fake credentials
os.environ.update(AWS_DEFAULT_REGION="us-east-1", AWS_CONFIG_FILE="/dev/null", AWS_SHARED_CREDENTIALS_FILE="/dev/null",
                  MOTO_ACCOUNT_ID=ACCOUNT)
os.environ.pop("AWS_PROFILE", None)
os.environ.pop("AWS_ENDPOINT_URL", None)

import boto3
from botocore.awsrequest import AWSResponse
from moto import mock_aws

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location("a1b_roles", HERE / "a1b_roles.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
A = B.A

BUCKET = "pdr-tfstate-rehearsal"
# Plain words, no angle brackets: the messages go into XML error bodies, which must stay valid.
NO_ALLOW = "User: PRINCIPAL is not authorized to perform: ACTION because no identity-based policy allows the ACTION action"
DENY_RES = "User: PRINCIPAL is not authorized to perform: ACTION with an explicit deny in a resource-based policy"
ROLES = ("deploy", "cleanup", "run", "audit")


class Raw:
    def __init__(self, data: bytes):
        self.data = data

    def stream(self, **_):
        yield self.data


def resp(status: int, code: str = "", message: str = "") -> AWSResponse:
    data = (f"<?xml version=\"1.0\" encoding=\"UTF-8\"?><Error><Code>{code}</Code><Message>{message}</Message>"
            "</Error>").encode() if code else b""
    return AWSResponse("https://rehearsal", status, {"x-amz-request-id": "rehearsal", "ETag": '"00000000000000000000000000000000"'}, Raw(data))


class Policies:
    """Each role's decisions on leases/*, as level M found them, plus one scenario's fault."""

    def __init__(self, fault: dict):
        self.role, self.fault = None, fault

    def __call__(self, request, **_):
        out = self.decide(request)
        if out is not None:
            request.url = request.url.replace(BUCKET, "rehearsal-sink-absent")
        return out

    def decide(self, request):
        path = request.url.split("?")[0]
        if "/leases/" not in path:
            return None
        m, h, role = request.method, request.headers, self.role
        im, inm = h.get("If-Match"), h.get("If-None-Match")
        im = im.decode() if isinstance(im, bytes) else im
        inm = inm.decode() if isinstance(inm, bytes) else inm
        f = self.fault.get(role, {})
        if m == "PUT":
            self.puts = getattr(self, "puts", 0) + 1
            if f.get("server_error_at_put") == self.puts:
                return resp(500, "InternalError", "internal error")
        if m in ("GET", "HEAD"):
            if role == "run" and not f.get("run_can_read"):
                return resp(403, "AccessDenied", NO_ALLOW)
            return None
        if m == "PUT":
            if role in ("run", "audit") and not f.get("may_write"):
                return resp(403, "AccessDenied", NO_ALLOW)
            if im is None and inm is None and not f.get("unconditional_accepted"):
                return resp(403, "AccessDenied", DENY_RES)
            if im == "*" or (inm is not None and inm != "*"):
                return resp(501, "NotImplemented", "not implemented")
            return None
        if m == "DELETE" and not f.get("delete_accepted"):
            return resp(403, "AccessDenied", DENY_RES)
        return None


def run(sc: dict, out: Path, name: str) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    pol = Policies(sc.get("fault", {}))
    results = {}
    printed = io.StringIO()
    arns = []
    with mock_aws(), contextlib.redirect_stdout(printed):
        admin = boto3.client("s3", region_name="us-east-1")
        admin.create_bucket(Bucket=BUCKET)
        admin.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
        if not sc.get("no_registry"):
            admin.put_object(Bucket=BUCKET, Key=B.REGISTRY_KEY, Body=b'{"deployments": []}')
        if sc.get("second_state_bucket"):
            admin.create_bucket(Bucket="pdr-tfstate-other")
        if sc.get("key_exists"):
            admin.put_object(Bucket=BUCKET, Key=f"leases/a1b-validation-{sc['date']}-{sc['token']}-deploy.json", Body=b"{}")
        iam = boto3.client("iam", region_name="us-east-1")
        trust = json.dumps({"Version": "2012-10-17", "Statement": []})
        for r in ROLES:
            arns.append(iam.create_role(RoleName=f"pdr-github-{r}", Path="/pdr/", AssumeRolePolicyDocument=trust)["Role"]["Arn"])
        orig = A.Guarded.client

        def client(self):
            c = orig(self)
            c.meta.events.register_first("before-send.s3", pol)
            return c

        A.Guarded.client = client
        try:
            plan_path = out / "plan.json"
            sys.argv = ["a1b_roles.py", "plan", "--out", str(plan_path), "--token", sc.get("plan_token", sc["token"])]
            rc = B.main({})
            results["plan"] = rc
            if rc != 0:
                return {"results": results, "objects": {}, "leaks": 0}
            plan = json.loads(plan_path.read_text())
            plan["date"] = sc["date"]
            plan["keys"] = B.keys_for(sc["date"], sc["token"])
            if sc.get("tamper_plan"):
                plan["keys"]["deploy"] = "leases/other.json"
            plan_path.write_text(json.dumps(plan))
            sts = boto3.client("sts", region_name="us-east-1")
            for r in ROLES:
                A.OPS.clear()
                A.LOG.clear()
                pol.role, pol.puts = r, 0
                creds_role = sc.get("assume", {}).get(r, r)
                role_arn = iam.get_role(RoleName=f"pdr-github-{creds_role}")["Role"]["Arn"]
                c = sts.assume_role(RoleArn=role_arn, RoleSessionName=f"a1b-{r}")["Credentials"]
                secret_arn = iam.get_role(RoleName=f"pdr-github-{r}")["Role"]["Arn"]
                if sc.get("secret_account"):
                    secret_arn = secret_arn.replace(ACCOUNT, sc["secret_account"])
                env = {"GITHUB_REF": sc.get("ref", "refs/heads/main"),
                       "GITHUB_WORKFLOW_REF": sc.get("workflow_ref", "owner/repo/.github/workflows/campaign.yml@refs/heads/main"),
                       "PDR_ROLE_ARN": secret_arn}
                if r == "run":
                    env["STATE_BUCKET"] = sc.get("state_bucket_secret", BUCKET)
                creds = {"AWS_ACCESS_KEY_ID": c["AccessKeyId"], "AWS_SECRET_ACCESS_KEY": c["SecretAccessKey"],
                         "AWS_SESSION_TOKEN": c["SessionToken"]}
                saved = {k: os.environ.get(k) for k in creds}
                os.environ.update(creds)
                sys.argv = ["a1b_roles.py", "role", "--role", r, "--plan", str(plan_path), "--out", str(out / f"a1b-{r}.json")]
                try:
                    rc = B.main(env)
                finally:
                    for k, v in saved.items():
                        if v is None:
                            os.environ.pop(k, None)
                        else:
                            os.environ[k] = v
                rep = json.loads((out / f"a1b-{r}.json").read_text())
                results[r] = {"rc": rc, "stopped": rep.get("stopped"), "critical": rep.get("critical"),
                              "steps": sum(1 for s in rep["steps"] if "step" in s), "operations": rep.get("operations")}
                if rc != 0:
                    break  # the workflow's needs chain stops the later jobs
        finally:
            A.Guarded.client = orig
        objects = {}
        for k in sorted(o["Key"] for o in admin.list_objects_v2(Bucket=BUCKET, Prefix="leases/").get("Contents", [])):
            v = admin.list_object_versions(Bucket=BUCKET, Prefix=k)
            body = json.loads(admin.get_object(Bucket=BUCKET, Key=k)["Body"].read() or b"{}")
            objects[k] = {"versions": len(v.get("Versions", [])), "markers": len(v.get("DeleteMarkers", [])),
                          "status": body.get("status"), "generation": body.get("generation"),
                          "owner": (body.get("holder") or {}).get("owner_id")}
    sys.stdout.write(printed.getvalue())
    texts = [p.read_text() for p in out.glob("a1b-*.json")] + [plan_path.read_text(), printed.getvalue()]
    secrets_ = [BUCKET, ACCOUNT, *arns, sc.get("state_bucket_secret", BUCKET)]
    leaks = [t for t in texts if any(x in t for x in secrets_)]
    return {"results": results, "objects": objects, "leaks": len(leaks)}


BASE = {"token": "0a1b2c3d", "date": "20261213"}
SCENARIOS = [
    ("all four roles as the deployed policies say", {}, "all"),
    ("the plan token is not 8 hex characters", {"plan_token": "xyz"}, "plan"),
    ("dispatched from another branch", {"ref": "refs/heads/feature"}, "deploy"),
    ("run from another workflow file", {"workflow_ref": "owner/repo/.github/workflows/other.yml@refs/heads/main"},
     "deploy"),
    ("the role ARN secret names another account", {"secret_account": "2" * 12}, "deploy"),
    ("deploy's job holds the cleanup role", {"assume": {"deploy": "cleanup"}}, "deploy"),
    ("the plan names a key outside the scope", {"tamper_plan": True}, "deploy"),
    ("two state buckets", {"second_state_bucket": True}, "deploy"),
    ("the deploy key already exists", {"key_exists": True}, "deploy"),
    ("deploy: unconditional write accepted", {"fault": {"deploy": {"unconditional_accepted": True}}}, "deploy!"),
    ("cleanup: deletion accepted", {"fault": {"cleanup": {"delete_accepted": True}}}, "cleanup!"),
    ("deploy: an unexpected 500 at the second create", {"fault": {"deploy": {"server_error_at_put": 2}}}, "deploy"),
    ("run: PDR_STATE_BUCKET names another bucket", {"state_bucket_secret": "pdr-tfstate-wrong"}, "run"),
    ("run: the registry is absent (bucket not shown)", {"no_registry": True}, "run"),
    ("run: a lease read is allowed (A-80 not granted)", {"fault": {"run": {"run_can_read": True}}}, "run!"),
    ("audit: a lease write is accepted", {"fault": {"audit": {"may_write": True}}}, "audit!"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    root = Path(ap.parse_args().out)
    rows, bad = [], 0
    for i, (name, extra, expect) in enumerate(SCENARIOS, 1):
        sc = {**BASE, **extra}
        print(f"\n=== {i:02} {name}")
        r = run(sc, root / f"{i:02}", name)
        res = r["results"]
        critical = expect.endswith("!")
        where = expect.rstrip("!")
        if where == "all":
            ok = all(res.get(x, {}).get("rc") == 0 for x in ROLES) and r["objects"] == {
                B.keys_for(sc["date"], sc["token"])["deploy"]: {"versions": 5, "markers": 0, "status": "released",
                                                                 "generation": 2, "owner": f"a1b-cleanup-{sc['token']}"},
                B.keys_for(sc["date"], sc["token"])["cleanup"]: {"versions": 3, "markers": 0, "status": "released",
                                                                  "generation": 1, "owner": f"a1b-cleanup-{sc['token']}"}}
        elif where == "plan":
            ok = res.get("plan") == 2 and "deploy" not in res
        else:
            stopped = res.get(where, {})
            later = ROLES[ROLES.index(where) + 1:]
            ok = stopped.get("rc") == 1 and bool(stopped.get("critical")) == critical and not any(x in res for x in later)
        ok = ok and r["leaks"] == 0
        bad += not ok
        rows.append({"scenario": name, "expected": expect, "ok": ok, "results": res, "objects": r["objects"],
                     "leaks": r["leaks"]})
        print(f"--> {'OK' if ok else 'UNEXPECTED'} {json.dumps({k: (v if isinstance(v, int) else v.get('stopped')) for k, v in res.items()})[:200]}")
    (root / "summary.json").write_text(json.dumps(rows, indent=1, default=str))
    print(f"\n{len(rows) - bad}/{len(rows)} scenarios as expected")
    print("summary sha256", hashlib.sha256((root / "summary.json").read_bytes()).hexdigest())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
