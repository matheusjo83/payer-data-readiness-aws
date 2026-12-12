#!/usr/bin/env python3
"""Offline rehearsal of the A1a resumption (`a1a_lease.py --resume-from 7`) against moto.

Usage: a1a_rehearsal.py --out DIR

Never touches AWS: moto intercepts every call in process, and the credentials and config files
are pointed at /dev/null. moto does not evaluate bucket policies, so the W4 refusals (and every
fault) are injected at the HTTP layer by a `before-send` handler registered first on each S3
client of the script; the script itself runs unmodified. Each scenario seeds the bucket the way
the first run left it (acquire + renew by the project's lease code, so two versions), writes a
prior report in the first run's shape, runs the script's `main()`, and checks the outcome and the
objects afterwards.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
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
from botocore.exceptions import EndpointConnectionError
from moto import mock_aws

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("a1a_lease", HERE / "a1a_lease.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
L = A.L

BUCKET, TOKEN = "rehearsal-state", "4a559e8d"
DEP = f"a1-validation-{A.DATE}-{TOKEN}"
KEY, RACE = L.key_for(DEP), L.key_for(DEP + "-race")
# Plain words, no angle brackets: the message goes into an XML error body, which must stay valid
# for botocore to read the error code and message.
DENY = ("User: PRINCIPAL is not authorized to perform: s3:PutObject on resource: OBJECT "
        "with an explicit deny in a resource-based policy")
# moto evaluates some bucket-policy denies itself; the rehearsal policy denies an unrelated action so
# that every W4 refusal comes from the injection below (its hash is still checked by the script)
POLICY = {"Version": "2012-10-17", "Statement": [{"Sid": "Unrelated", "Effect": "Deny", "Principal": "*",
                                                   "Action": "s3:PutBucketTagging",
                                                   "Resource": f"arn:aws:s3:::{BUCKET}"}]}


class Raw:
    def __init__(self, data: bytes):
        self.data = data

    def stream(self, **_):
        yield self.data


def resp(status: int, code: str = "", message: str = "") -> AWSResponse:
    data = (f"<?xml version=\"1.0\" encoding=\"UTF-8\"?><Error><Code>{code}</Code><Message>{message}</Message>"
            "</Error>").encode() if code else b""
    headers = {"x-amz-request-id": "rehearsal", "ETag": "\"00000000000000000000000000000000\""}
    return AWSResponse("https://rehearsal", status, headers, Raw(data))


def key_of(request) -> str:
    path = request.url.split("?")[0].split(".amazonaws.com", 1)[-1]
    return path.split(f"/{BUCKET}/", 1)[-1] if f"/{BUCKET}/" in path else path.lstrip("/")


class Faults:
    """W4 as the real bucket enforces it, plus one scenario's fault. botocore runs every
    `before-send` handler, moto's too, so an injected answer also points the request at a bucket
    that does not exist: moto then fails it without writing anything."""

    def __init__(self, scenario: dict, side):
        self.s, self.side, self.race_puts = scenario, side, 0

    def __call__(self, request, **kw):
        out = self.decide(request)
        if out is not None:
            request.url = request.url.replace(BUCKET, "rehearsal-sink-absent")
        return out

    def decide(self, request):
        k, m, h = key_of(request), request.method, request.headers
        if not k.startswith("leases/"):
            return None
        im, inm = h.get("If-Match"), h.get("If-None-Match")
        if m == "PUT":
            if isinstance(im, bytes):
                im = im.decode()
            if isinstance(inm, bytes):
                inm = inm.decode()
            if k == RACE:
                self.race_puts += 1
                f = self.s.get("race_fault")
                if f and self.race_puts == f["nth"]:
                    if f["kind"] == "connectivity":
                        request.url = request.url.replace(BUCKET, "rehearsal-sink-absent")
                        raise EndpointConnectionError(endpoint_url="https://rehearsal")
                    if f["kind"] == "403":
                        return resp(403, "AccessDenied", DENY)
                    if f["kind"] == "200":
                        return resp(200)
                if self.s.get("tamper_main_at_race_put") == self.race_puts:
                    cur = self.side.head_object(Bucket=BUCKET, Key=KEY)["ETag"]
                    other = {"schema": L.SCHEMA, "deployment_id": DEP, "status": "held", "generation": 2,
                             "holder": {"kind": "cleanup", "run_id": "other", "owner_id": "other-process"}}
                    self.side.put_object(Bucket=BUCKET, Key=KEY, Body=json.dumps(other).encode(), IfMatch=cur)
            if im is None and inm is None:
                return resp(403, "AccessDenied", DENY)
            if im == "*":
                return resp(501, "NotImplemented", "A header you provided implies functionality that is not implemented")
            if inm is not None and inm != "*":
                f = self.s.get("step7", "501")
                if f == "connectivity":
                    request.url = request.url.replace(BUCKET, "rehearsal-sink-absent")
                    raise EndpointConnectionError(endpoint_url="https://rehearsal")
                return {"403": resp(403, "AccessDenied", DENY),
                        "403-unattributed": resp(403, "AccessDenied", "Access Denied"),
                        "501": resp(501, "NotImplemented", "not implemented"),
                        "412": resp(412, "PreconditionFailed", "At least one of the pre-conditions you specified did not hold"),
                        "200": resp(200)}[f]
        if m == "DELETE" and not self.s.get("allow_delete"):
            return resp(403, "AccessDenied", DENY)
        return None


def seed(s3, owner: str) -> dict:
    s3.create_bucket(Bucket=BUCKET)
    s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
    s3.put_bucket_policy(Bucket=BUCKET, Policy=json.dumps(POLICY))
    lease = L.Lease(L.S3Store(s3, BUCKET), DEP, L.Holder("breakglass", "a1a", 900, owner_id=owner), ttl_s=600,
                    safety_s=60)
    lease.acquire()
    lease.renew()
    v = s3.list_object_versions(Bucket=BUCKET, Prefix=KEY)
    return {"token": TOKEN, "keys": [KEY, RACE], "steps": [{"step": n} for n in range(1, 7)],
            "stopped": "step 6 (write with If-Match: *): got 501 NotImplemented (other), expected 403 authorization",
            "finished": "rehearsal",
            "versions": {KEY: {"versions": [{"id": x["VersionId"], "latest": x["IsLatest"], "size": x["Size"],
                                             "etag": x["ETag"]} for x in v["Versions"]], "delete_markers": []},
                         RACE: {"versions": [], "delete_markers": []}}}


SCENARIOS = [
    # name, scenario, expected rc, expected stop substring (None: completes), critical
    ("valid resume, step 7 refused by S3 (501)", {"step7": "501"}, 0, None, False),
    ("valid resume, step 7 refused by W4 (403, resource-policy deny named)", {"step7": "403"}, 0, None, False),
    ("valid resume, step 7 403 without attribution", {"step7": "403-unattributed"}, 0, None, False),
    ("step 7 412 (other code)", {"step7": "412"}, 1, "step 7", False),
    ("step 7 unexpected 2xx", {"step7": "200"}, 1, "write accepted", True),
    ("step 7 connectivity failure", {"step7": "connectivity"}, 1, "connectivity", False),
    ("prior report ETag diverges from the bucket", {"prior_etag": '"ffffffffffffffffffffffffffffffff"'}, 1,
     "versions differ", False),
    ("object modified by another process before the run", {"third_version": True}, 1, "versions differ", False),
    ("object modified by another process during the rounds", {"tamper_main_at_race_put": 3}, 1,
     "no longer belongs to this holder", False),
    ("unexpected ownership", {"owner": "someone-else"}, 1, "content is not the first run's", False),
    ("race key already written by another process", {"race_exists": True}, 1, "leases/ holds 2 object(s)", False),
    ("token outside the authorized resumption", {"token": "deadbeef"}, 1, "not the authorized first run", False),
    ("prior report naming another key", {"prior_keys": ["leases/other.json", RACE]}, 1,
     "not the authorized first run", False),
    ("wrong account", {"account": "2" * 12}, 1, "account", False),
    ("race attempt refused with 403", {"race_fault": {"nth": 5, "kind": "403"}}, 1, "outside the protocol", False),
    ("race attempt connectivity failure", {"race_fault": {"nth": 4, "kind": "connectivity"}}, 1,
     "outside the protocol", False),
    ("race with two winners (loser gets 2xx)", {"race_fault": {"nth": 5, "kind": "200"}}, 1,
     "participants acquired", True),
    ("deletion accepted (2xx)", {"allow_delete": True}, 1, "accepted with 204", True),
]


def run(name: str, sc: dict, out: Path, idx: int) -> dict:
    A.OPS.clear()
    A.LOG.clear()
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        prior = seed(s3, sc.get("owner", f"a1a-{TOKEN}"))
        if "prior_etag" in sc:
            next(v for v in prior["versions"][KEY]["versions"] if v["latest"])["etag"] = sc["prior_etag"]
        if "prior_keys" in sc:
            prior["keys"] = sc["prior_keys"]
        if sc.get("third_version"):
            cur = s3.head_object(Bucket=BUCKET, Key=KEY)["ETag"]
            s3.put_object(Bucket=BUCKET, Key=KEY, Body=b'{"x":1}', IfMatch=cur)
        if sc.get("race_exists"):
            s3.put_object(Bucket=BUCKET, Key=RACE, Body=b"{}", IfNoneMatch="*")
        pol = json.loads(s3.get_bucket_policy(Bucket=BUCKET)["Policy"])
        canon = hashlib.sha256(json.dumps(pol, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        prior_path, rep_path = out / f"{idx:02}-prior.json", out / f"{idx:02}-report.json"
        prior_path.write_text(json.dumps(prior))
        rep_path.unlink(missing_ok=True)
        faults = Faults(sc, boto3.client("s3", region_name="us-east-1"))
        orig = A.Guarded.client

        def client(self):
            c = orig(self)
            c.meta.events.register_first("before-send.s3", faults)
            return c

        A.Guarded.client = client
        sys.argv = ["a1a_lease.py", "--bucket", BUCKET, "--policy-sha256", canon, "--out", str(rep_path),
                    "--token", sc.get("token", TOKEN), "--profile", "", "--resume-from", "7",
                    "--prior-report", str(prior_path), "--expect-account", sc.get("account", ACCOUNT)]
        print(f"\n=== {idx:02} {name}")
        try:
            rc = A.main()
        finally:
            A.Guarded.client = orig
        rep = json.loads(rep_path.read_text())
        mv = s3.list_object_versions(Bucket=BUCKET, Prefix=KEY)
        rv = s3.list_object_versions(Bucket=BUCKET, Prefix=RACE)
        all_keys = sorted(o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", []))
    return {"rc": rc, "report": rep, "main_versions": len(mv.get("Versions", [])),
            "main_markers": len(mv.get("DeleteMarkers", [])), "race_versions": len(rv.get("Versions", [])),
            "keys": all_keys}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    # the guard itself, outside any scenario
    g = A.Guarded.__new__(A.Guarded)
    g.keys = {KEY, RACE}
    refused = 0
    for k in ("leases/other.json", "state/terraform.tfstate", f"leases/a1-validation-{A.DATE}-deadbeef.json", KEY + "x"):
        try:
            g.guard(k)
        except A.Stop:
            refused += 1
    rows, failures = [], 0
    print(f"guard: {refused}/4 out-of-scope keys refused")
    failures += refused != 4
    for i, (name, sc, rc_want, stop_want, crit_want) in enumerate(SCENARIOS, 1):
        r = run(name, sc, out, i)
        rep = r["report"]
        stop = rep.get("stopped") or ""
        ok = r["rc"] == rc_want and (stop_want is None and not stop or stop_want and stop_want in stop) \
            and rep.get("critical") == crit_want and set(r["keys"]) <= {KEY, RACE}
        if rc_want == 0:
            rounds = rep["rounds"]
            ok = ok and len(rounds) == 10 and all(x["pass"] and x["wins"] == 1 and x["refusals"] == 1 for x in rounds) \
                and r["main_versions"] == 3 and r["race_versions"] == 20 and r["main_markers"] == 0 \
                and rep["versions"][KEY]["delete_markers"] == []
            s7 = next(s for s in rep["steps"] if s.get("step") == 7)
            want7 = {"501": "refused by S3 (501)", "403": "W4 shown",
                     "403-unattributed": "W4 attribution not shown"}[sc["step7"]]
            ok = ok and s7["pass"] is True and want7 in s7["shows"]
            # the deletions: W4 named in S3's message (the injected deny is attributed)
            ok = ok and all("W4 shown" in s.get("shows", "") for s in rep["steps"] if s.get("step") == 10)
        rows.append({"scenario": name, "rc": r["rc"], "stopped": stop, "critical": rep.get("critical"),
                     "rounds": len(rep["rounds"]), "main_versions": r["main_versions"],
                     "race_versions": r["race_versions"], "delete_markers": r["main_markers"],
                     "step7": next((s.get("shows") for s in rep["steps"] if s.get("step") == 7), None),
                     "operations": rep.get("operations"), "ok": ok})
        failures += not ok
        print(f"--> {'OK' if ok else 'UNEXPECTED'} rc={r['rc']} stop={stop[:90]!r}")
    (out / "summary.json").write_text(json.dumps({"guard_refused": refused, "scenarios": rows}, indent=1))
    print(f"\n{len(rows) - sum(not x['ok'] for x in rows)}/{len(rows)} scenarios as expected; guard {refused}/4")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
