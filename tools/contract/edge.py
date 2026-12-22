"""The AWS side of the local contract run (R-1): S3 and Secrets Manager at their real host names.

Runs in a container on an internal network, in front of moto in this process:
  443  HTTPS for *.s3.us-east-1.amazonaws.com and secretsmanager.us-east-1.amazonaws.com (network
       aliases, a run-only CA). Each request is matched to the role its credentials belong to and
       evaluated against that role's rendered policies (iam_eval) before moto sees it: a call the
       policies do not allow gets 403, as on AWS. Every decision is logged.
  80   the ECS credentials and metadata endpoint (169.254.170.2): each role its own access key.

A stand-in: it proves the calls, names and permissions of the contract, never S3's, IAM's or
Secrets Manager's own behaviour. PDR_PLATFORM=aws and the emulator refusals stay untouched.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import re
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote

import boto3
import iam_eval
from moto.server import DomainDispatcherApplication, create_backend_app
from werkzeug.serving import WSGIRequestHandler, make_server
from werkzeug.wrappers import Request

CONF = json.loads(Path("/r1/edge.json").read_text())
LOG = open("/out/requests.jsonl", "a", buffering=1)  # noqa: SIM115
LOCK = threading.Lock()
BY_KEY = {r["access_key"]: name for name, r in CONF["roles"].items()}
ACCOUNT, REGION = CONF["account"], CONF["region"]


def s3_target(req: Request) -> tuple[str, str]:
    host = req.host.split(":")[0]
    path = unquote(req.path).lstrip("/")
    m = re.match(r"^(.+)\.s3[.-]", host)
    if m:
        return m.group(1), path
    bucket, _, key = path.partition("/")
    return bucket, key


def s3_actions(req: Request) -> list[tuple[str, str]]:
    bucket, key = s3_target(req)
    q = parse_qs(req.query_string.decode(), keep_blank_values=True)
    b = f"arn:aws:s3:::{bucket}"
    obj = f"{b}/{key}"
    if not bucket:
        return [("s3:ListAllMyBuckets", "*")]
    if not key:
        if req.method == "POST" and "delete" in q:
            keys = re.findall(rb"<Key>(.*?)</Key>", req.get_data(cache=True))
            return [("s3:DeleteObject", f"{b}/{k.decode()}") for k in keys]
        if req.method in ("GET", "HEAD"):
            return [("s3:GetBucketLocation" if "location" in q else "s3:ListBucket", b)]
        return [("s3:CreateBucket", b)]
    if req.method in ("GET", "HEAD"):
        return [("s3:GetObjectVersion" if "versionId" in q else "s3:GetObject", obj)]
    if req.method == "DELETE":
        return [("s3:AbortMultipartUpload" if "uploadId" in q else "s3:DeleteObject", obj)]
    return [("s3:PutObject", obj)]


def actions(req: Request) -> list[tuple[str, str]]:
    target = req.headers.get("X-Amz-Target", "")
    if target.startswith("secretsmanager."):
        body = json.loads(req.get_data(cache=True) or b"{}")
        return [("secretsmanager:" + target.split(".")[1], body.get("SecretId", "*"))]
    return s3_actions(req)


def decide(req: Request) -> tuple[str | None, list, bool]:
    m = re.search(r"Credential=([^/]+)/", req.headers.get("Authorization", ""))
    key = m.group(1) if m else (req.args.get("X-Amz-Credential") or "").split("/")[0]
    role = BY_KEY.get(key)
    acts = actions(req)
    if role is None:
        return None, acts, False
    conf = CONF["roles"][role]
    for action, arn in acts:
        for policies in conf["policy_sets"]:  # identity policies, then the boundary: each must allow
            d = iam_eval.evaluate(policies, action, arn, {
                "aws:PrincipalArn": conf["arn"], "aws:RequestedRegion": REGION, "aws:SecureTransport": "true",
                "aws:PrincipalAccount": ACCOUNT})
            if d.result != iam_eval.ALLOW:
                return role, acts, False
    return role, acts, True


class Gate:
    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        req = Request(environ)
        role, acts, ok = decide(req)
        with LOCK:
            LOG.write(json.dumps({"t": round(time.time(), 3), "role": role, "method": req.method, "allowed": ok,
                                  "host": req.host, "calls": acts[:3], "count": len(acts)}) + "\n")
        if not ok:
            body = (b'{"__type":"AccessDeniedException","Message":"denied by the rendered policy"}'
                    if req.headers.get("X-Amz-Target") else
                    b"<Error><Code>AccessDenied</Code><Message>denied by the rendered policy</Message></Error>")
            start_response("403 Forbidden", [("Content-Length", str(len(body))), ("Connection", "close")])
            return [b"" if req.method == "HEAD" else body]
        data = getattr(req, "_cached_data", None)
        if data is not None:  # read for the decision: put it back
            if req.headers.get("X-Amz-Target"):  # moto gives its own ARN suffixes: a secret goes by its name
                body = json.loads(data)
                body["SecretId"] = body["SecretId"].split(":secret:")[-1][:-7]
                data = json.dumps(body).encode()
            environ["wsgi.input"] = io.BytesIO(data)
            environ["CONTENT_LENGTH"] = str(len(data))
        return self.app(environ, start_response)


class Quiet(WSGIRequestHandler):
    protocol_version = "HTTP/1.1"

    def log(self, *a, **k):
        pass


class Ecs(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        parts = self.path.strip("/").split("/")
        code, doc = 404, {}
        if parts[0] == "creds" and parts[-1] in CONF["roles"]:
            r = CONF["roles"][parts[-1]]
            exp = dt.datetime.now(dt.UTC) + dt.timedelta(hours=6)
            code, doc = 200, {"RoleArn": r["arn"], "AccessKeyId": r["access_key"], "SecretAccessKey": "r1",
                              "Token": "r1", "Expiration": exp.strftime("%Y-%m-%dT%H:%M:%SZ")}
        elif parts[0] == "v4":
            code, doc = 200, ({"Limits": {"CPU": 4, "Memory": 16384}} if parts[-1] == "task" else {})
        body = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def seed() -> None:
    """What Terraform creates before any task: the buckets and the empty key secrets."""
    kw = {"region_name": REGION, "endpoint_url": "http://127.0.0.1:5000", "aws_access_key_id": "admin",
          "aws_secret_access_key": "admin"}
    s3, sm = boto3.client("s3", **kw), boto3.client("secretsmanager", **kw)
    for name, b in CONF["buckets"].items():
        s3.create_bucket(Bucket=b)
        if name != "lakehouse":
            s3.put_bucket_versioning(Bucket=b, VersioningConfiguration={"Status": "Enabled"})
    for arn in CONF["empty_secrets"]:  # its name: the ARN without the 6-character suffix
        sm.create_secret(Name=arn.split(":secret:")[1][:-7])


def main() -> None:
    app = DomainDispatcherApplication(create_backend_app)
    plain = make_server("127.0.0.1", 5000, app, threaded=True, request_handler=Quiet)
    threading.Thread(target=plain.serve_forever, daemon=True).start()
    seed()
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", 80), Ecs).serve_forever, daemon=True).start()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain("/r1/tls/server.crt", "/r1/tls/server.key")
    tls = make_server("0.0.0.0", 443, Gate(app), threaded=True, request_handler=Quiet, ssl_context=ctx)
    print("ready", flush=True)
    tls.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
