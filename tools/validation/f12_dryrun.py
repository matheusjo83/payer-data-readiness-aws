#!/usr/bin/env python3
"""F-12 in AWS: the NAT gateway and VPC endpoint denies, by DryRun (block O-1; protocol in
docs/evidence/v0.8.0/o1-preparation.md, section 4). Runs only under the owner's O-1 authorization.

    python tools/validation/f12_dryrun.py --profile P --confirm F12 --out DIR [--token HEX8]

The operator's session (an AWS IAM Identity Center role) creates, in us-east-1 only:
  - one disposable, non-default VPC (10.254.0.0/24) and one /28 subnet: a NAT gateway needs a subnet;
  - one gateway VPC endpoint for S3 per tag case (no hourly charge): separate endpoints, so no case
    depends on a tag change becoming visible to IAM;
  - one private NAT gateway (no Elastic IP; billed by the hour, so only one): its tag cases are made
    by retagging it, each decision read twice, a disagreement recorded as inconclusive;
  - one temporary role, assumable only by the operator's own role, holding the live cleanup role's
    inline policy and the same managed policies (copied read only from pdr-github-cleanup). It is
    needed because the cleanup role trusts only GitHub's OIDC: no other principal can carry exactly
    those policies without an IAM change, and assuming a GitHub role outside its workflow is refused
    by the trust and not authorized.

Then, as the temporary role: DeleteVpcEndpoints and DeleteNatGateway with DryRun=true per case
(DryRunOperation = allowed, UnauthorizedOperation = denied; the encoded message is decoded by the
operator to record only the decision and whether an explicit deny matched), and one real
DeleteVpcEndpoints of the legitimate endpoint.

Safety:
  - every destructive call names an ID from this run's ledger, inside this run's VPC; a default VPC,
    or any VPC this run did not create, is refused before the call (Guard);
  - teardown runs in `finally`, by the operator, on the ledger only: endpoints, NAT gateway (waited to
    `deleted`, bounded), subnet, VPC, role; then an inventory by this run's deployment tag;
  - no SDK retry (one attempt per call); bounded polling for IAM propagation and NAT states;
  - the NAT gateway lives at most --max-nat-minutes (default 30): past it the run stops and tears down.
Exit: 0 every case as expected and nothing left; 2 a case differs or is inconclusive; 3 teardown
incomplete (CRITICAL: the owner decides, no automatic recovery); 4 refused before creating anything.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

REGION = "us-east-1"
PROJECT = "payer-data-readiness"
THROTTLED = ("RequestLimitExceeded", "Throttling", "ThrottlingException")
THROTTLE_ATTEMPTS, THROTTLE_BACKOFF_S, CREATE_PACE_S = 4, 2.0, 1.0  # first run (O-1) stopped on RequestLimitExceeded
# Second run (O-1): two endpoint DryRun calls were throttled (inconclusive). DryRun calls keep one
# attempt; they are spaced instead, as the NAT gateway's two reads already were.
DRYRUN_PACE_S = 3.0
SCOPES = ("all", "endpoints")  # endpoints: the seven endpoint cases and the real delete, no NAT gateway
VPC_CIDR, SUBNET_CIDR = "10.254.0.0/24", "10.254.0.0/28"
S3_SERVICE = f"com.amazonaws.{REGION}.s3"
CLEANUP_ROLE = "pdr-github-cleanup"
TOKEN_RE = re.compile(r"^[0-9a-f]{8}$")


def ids(token: str, stamp: str) -> dict:
    """Identifiers of this run: deployment ID and names as the campaign forms them (smoke profile)."""
    dep = f"smoke-{stamp}-f12{token[:4]}"
    return {"deployment": dep, "prefix": f"pdr-smoke-{stamp}-f12{token[:4]}", "role": f"pdr-f12-dryrun-{token}"}


def legit_tags(i: dict, suffix: str) -> dict:
    return {"pdr:project": PROJECT, "pdr:deployment-id": i["deployment"], "Name": f"{i['prefix']}-{suffix}"}


def cases(i: dict, suffix: str) -> dict:
    """Tag case -> (tags, expected decision). The six F-12 cases of the record, section 4, plus the
    legitimate resource. 'deny' is expected from the policies; which statement matched is recorded."""
    ok = legit_tags(i, suffix)
    def drop(k):
        return {x: v for x, v in ok.items() if x != k}
    return {
        "legitimate": (ok, "allow"),
        "project tag absent": (drop("pdr:project"), "deny"),
        "project tag wrong": ({**ok, "pdr:project": "other-project"}, "deny"),
        "deployment tag absent": (drop("pdr:deployment-id"), "deny"),
        "deployment malformed": ({**ok, "pdr:deployment-id": "smoke-f12-malformed"}, "deny"),
        "Name absent": (drop("Name"), "deny"),
        "Name foreign": ({**ok, "Name": f"other-{i['prefix']}-{suffix}"}, "deny"),
    }


def tag_list(tags: dict) -> list:
    return [{"Key": k, "Value": v} for k, v in sorted(tags.items())]


class Refused(Exception):
    """A guard refused an operation; nothing was called."""


@dataclass
class Ledger:
    """What this run created; the only IDs any destructive call may name."""
    vpc: str | None = None
    subnet: str | None = None
    endpoints: dict = field(default_factory=dict)  # case -> id
    nat: str | None = None
    role: str | None = None
    deleted: set = field(default_factory=set)


@dataclass
class Guard:
    default_vpcs: frozenset
    ledger: Ledger

    def check(self, kind: str, rid: str, vpc: str | None) -> None:
        own = {"vpc": {self.ledger.vpc}, "subnet": {self.ledger.subnet}, "nat": {self.ledger.nat},
               "endpoint": set(self.ledger.endpoints.values())}[kind]
        if not rid or rid not in own:
            raise Refused(f"{kind} {rid!r} is not in this run's ledger")
        if vpc is None or vpc in self.default_vpcs:
            raise Refused(f"{kind} {rid}: VPC unknown or default: never a target")
        if vpc != self.ledger.vpc:
            raise Refused(f"{kind} {rid}: VPC {vpc} is not this run's VPC")


def _code(exc) -> str:
    return getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)


class Run:
    def __init__(self, operator, token: str, stamp: str, clock=time, max_nat_s: int = 1800, poll_s: float = 5.0,
                 only: str = "all"):
        if only not in SCOPES:
            raise ValueError(f"only: one of {SCOPES}")
        self.only = only
        self.op = operator  # boto3.Session of the operator
        self.token, self.i = token, ids(token, stamp)
        self.clock, self.max_nat_s, self.poll_s = clock, max_nat_s, poll_s
        self.ledger = Ledger()
        self.report = {"schema": 1, "token": token, "deployment_id": self.i["deployment"], "steps": [], "cases": [],
                       "teardown": [], "inventory_after": None, "critical": False, "stopped": None}
        self.nat_created_at = None

    # --- helpers -------------------------------------------------------------------------------
    def client(self, svc, session=None):
        from botocore.config import Config
        return (session or self.op).client(svc, region_name=REGION, config=Config(retries={"total_max_attempts": 1}))

    def create_call(self, fn, **kw):
        """A creation call, retried only when EC2 throttles it (RequestLimitExceeded, Throttling: the
        request was rejected, not performed), at most THROTTLE_ATTEMPTS times with backoff. Every
        other error, and every destructive or DryRun call, keeps one attempt. The endpoints and the
        NAT gateway also carry a ClientToken, so a retry can never create a second resource."""
        for attempt in range(1, THROTTLE_ATTEMPTS + 1):
            try:
                return fn(**kw)
            except Exception as exc:  # only throttling is retried; everything else is raised
                if _code(exc) not in THROTTLED or attempt == THROTTLE_ATTEMPTS:
                    raise
                self.report["throttle_retries"] = self.report.get("throttle_retries", 0) + 1
                self.clock.sleep(THROTTLE_BACKOFF_S * 2 ** (attempt - 1))
        raise AssertionError("unreachable")

    def step(self, name, **kw):
        self.report["steps"].append({"step": name, "at": datetime.now(UTC).isoformat(timespec="seconds"), **kw})

    def wait(self, what, check, limit_s):
        start = self.clock.monotonic()
        while True:
            if check():
                return True
            if self.clock.monotonic() - start > limit_s:
                raise TimeoutError(f"{what}: not reached within {limit_s} s")
            self.clock.sleep(self.poll_s)

    # --- preflight -----------------------------------------------------------------------------
    def preflight(self):
        sts, ec2 = self.client("sts"), self.client("ec2")
        ident = sts.get_caller_identity()
        if ":assumed-role/AWSReservedSSO_" not in ident["Arn"]:
            raise Refused("the operator's Identity Center session is required")
        self.account = ident["Account"]
        self.operator_role = ident["Arn"].split("/")[1]
        vpcs = ec2.describe_vpcs()["Vpcs"]
        self.guard = Guard(frozenset(v["VpcId"] for v in vpcs if v.get("IsDefault")), self.ledger)
        found = ec2.describe_vpcs(Filters=[{"Name": "tag:pdr:deployment-id", "Values": [self.i["deployment"]]}])["Vpcs"]
        if found:
            raise Refused("resources with this run's deployment ID already exist")
        self.step("preflight", ok=True, default_vpcs=len(self.guard.default_vpcs))

    # --- creation ------------------------------------------------------------------------------
    def create(self):
        ec2 = self.client("ec2")
        vpc = self.create_call(ec2.create_vpc, CidrBlock=VPC_CIDR,
                               TagSpecifications=[{"ResourceType": "vpc", "Tags": tag_list(legit_tags(self.i, "vpc"))}])
        self.ledger.vpc = vpc["Vpc"]["VpcId"]
        if self.ledger.vpc in self.guard.default_vpcs:
            raise Refused("the created VPC is a default VPC")
        sub = self.create_call(ec2.create_subnet, VpcId=self.ledger.vpc, CidrBlock=SUBNET_CIDR,
                               TagSpecifications=[{"ResourceType": "subnet", "Tags": tag_list(legit_tags(self.i, "subnet"))}])
        self.ledger.subnet = sub["Subnet"]["SubnetId"]
        for name, (tags, _exp) in cases(self.i, "s3").items():
            ep = self.create_call(ec2.create_vpc_endpoint, VpcEndpointType="Gateway", VpcId=self.ledger.vpc,
                                  ServiceName=S3_SERVICE, ClientToken=f"pdr-f12-{self.token}-ep-{name}"[:64],
                                  TagSpecifications=[{"ResourceType": "vpc-endpoint", "Tags": tag_list(tags)}])
            self.ledger.endpoints[name] = ep["VpcEndpoint"]["VpcEndpointId"]
            self.clock.sleep(CREATE_PACE_S)  # EC2's mutating-call rate: pace the seven creations
        if self.only == "endpoints":
            self.step("create", vpc=True, subnet=True, endpoints=len(self.ledger.endpoints), nat=None)
            self.role_create()
            return
        nat = self.create_call(ec2.create_nat_gateway, SubnetId=self.ledger.subnet, ConnectivityType="private",
                               ClientToken=f"pdr-f12-{self.token}-nat",
                               TagSpecifications=[{"ResourceType": "natgateway", "Tags": tag_list(legit_tags(self.i, "nat"))}])
        self.ledger.nat = nat["NatGateway"]["NatGatewayId"]
        self.nat_created_at = self.clock.monotonic()
        self.step("create", vpc=True, subnet=True, endpoints=len(self.ledger.endpoints), nat="private")
        self.role_create()

    def role_create(self):
        iam = self.client("iam")
        op_role = iam.get_role(RoleName=self.operator_role)["Role"]["Arn"]
        trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"AWS": op_role}, "Action": "sts:AssumeRole"}]}
        names = iam.list_role_policies(RoleName=CLEANUP_ROLE)["PolicyNames"]
        attached = [a["PolicyArn"] for a in iam.list_attached_role_policies(RoleName=CLEANUP_ROLE)["AttachedPolicies"]]
        if len(names) != 1 or not attached:
            raise Refused("the cleanup role's policies are not as expected (one inline, managed attached)")
        inline = iam.get_role_policy(RoleName=CLEANUP_ROLE, PolicyName=names[0])["PolicyDocument"]
        self.role_arn = iam.create_role(RoleName=self.i["role"], Path="/pdr-f12/", AssumeRolePolicyDocument=json.dumps(trust),
                        MaxSessionDuration=3600, Tags=tag_list({"pdr:project": PROJECT, "pdr:deployment-id": self.i["deployment"]}))["Role"]["Arn"]
        self.ledger.role = self.i["role"]
        iam.put_role_policy(RoleName=self.ledger.role, PolicyName="cleanup-copy",
                            PolicyDocument=inline if isinstance(inline, str) else json.dumps(inline))
        for arn in attached:
            iam.attach_role_policy(RoleName=self.ledger.role, PolicyArn=arn)
        self.step("role", managed=len(attached), inline="copy of the cleanup role's")

    def assume(self):
        import boto3
        sts = self.client("sts")
        arn = self.role_arn
        creds = {}

        def ok():
            try:
                creds.update(sts.assume_role(RoleArn=arn, RoleSessionName=f"pdr-f12-{self.token}", DurationSeconds=900)["Credentials"])
                return True
            except Exception as exc:
                if _code(exc) != "AccessDenied":
                    raise
                return False
        self.wait("assume the temporary role", ok, 120)
        names = (("access_key_id", "AccessKeyId"), ("secret_access_key", "SecretAccessKey"), ("session_token", "SessionToken"))
        return boto3.Session(region_name=REGION, **{f"aws_{k}": creds[v] for k, v in names})

    # --- decisions -----------------------------------------------------------------------------
    def decide(self, call) -> dict:
        """Run a DryRun call; returns the decision and, for a denial, what the decoded message says."""
        try:
            call()
            return {"decision": "error", "detail": "the DryRun call returned without DryRunOperation"}
        except Exception as exc:  # noqa: BLE001  any failure: recorded, then the teardown or the report
            code = _code(exc)
            if code == "DryRunOperation":
                return {"decision": "allow"}
            if code == "UnauthorizedOperation":
                return {"decision": "deny", **self.explain(exc)}
            return {"decision": "error", "detail": code}

    def explain(self, exc) -> dict:
        m = re.search(r"Encoded authorization failure message: (\S+)", str(exc))
        if not m:
            return {"explicit_deny": None}
        try:
            msg = json.loads(self.client("sts").decode_authorization_message(EncodedMessage=m.group(1))["DecodedMessage"])
            ctx = msg.get("context", {}) if isinstance(msg, dict) else {}
            return {"explicit_deny": bool(msg.get("explicitDeny")), "matched": len(msg.get("matchedStatements", {}).get("items", [])),
                    "action": ctx.get("action")}
        except Exception as e:  # noqa: BLE001  recorded, never fatal: the decision stands
            return {"explicit_deny": None, "decode_error": _code(e)}

    def nat_check(self):
        if self.clock.monotonic() - self.nat_created_at > self.max_nat_s:
            raise TimeoutError("the NAT gateway reached its maximum lifetime")

    def run_cases(self, role):
        ec2_role, ec2 = self.client("ec2", role), self.client("ec2")
        for name, (_tags, exp) in cases(self.i, "s3").items():
            eid = self.ledger.endpoints[name]
            self.guard.check("endpoint", eid, self.ledger.vpc)
            self.clock.sleep(DRYRUN_PACE_S)
            d = self.decide(lambda e=eid: ec2_role.delete_vpc_endpoints(VpcEndpointIds=[e], DryRun=True))
            self.report["cases"].append({"resource": "vpc-endpoint", "case": name, "expected": exp, **d, "pass": d["decision"] == exp})
        if self.only == "endpoints":
            self.real_delete(ec2_role)
            return
        self.wait("NAT gateway available", lambda: self.nat_state() in ("available", "failed"), min(600, self.max_nat_s))
        for name, (tags, exp) in cases(self.i, "nat").items():
            self.nat_check()
            self.guard.check("nat", self.ledger.nat, self.ledger.vpc)
            self.retag_nat(ec2, tags)
            first = self.decide(lambda: ec2_role.delete_nat_gateway(NatGatewayId=self.ledger.nat, DryRun=True))
            self.clock.sleep(3)
            second = self.decide(lambda: ec2_role.delete_nat_gateway(NatGatewayId=self.ledger.nat, DryRun=True))
            agree = first["decision"] == second["decision"]
            self.report["cases"].append({"resource": "nat-gateway", "case": name, "expected": exp, **first,
                                         "second": second["decision"], "consistent": agree,
                                         "pass": agree and first["decision"] == exp})
        self.retag_nat(ec2, legit_tags(self.i, "nat"))
        self.real_delete(ec2_role)

    def real_delete(self, ec2_role):
        # One real removal by the temporary role: the legitimate endpoint, inside this run's VPC.
        eid = self.ledger.endpoints["legitimate"]
        self.guard.check("endpoint", eid, self.ledger.vpc)
        res = ec2_role.delete_vpc_endpoints(VpcEndpointIds=[eid])
        ok = not res.get("Unsuccessful")
        if ok:
            self.ledger.deleted.add(eid)
        self.report["cases"].append({"resource": "vpc-endpoint", "case": "legitimate, real delete", "expected": "allow",
                                     "decision": "allow" if ok else "error", "pass": ok})

    def nat_state(self) -> str:
        r = self.client("ec2").describe_nat_gateways(NatGatewayIds=[self.ledger.nat])["NatGateways"]
        return r[0]["State"] if r else "absent"

    def retag_nat(self, ec2, tags: dict):
        """The operator rewrites the NAT gateway's three identification tags (this run's NAT only)."""
        keys = ["pdr:project", "pdr:deployment-id", "Name"]
        ec2.delete_tags(Resources=[self.ledger.nat], Tags=[{"Key": k} for k in keys])
        if tags:
            ec2.create_tags(Resources=[self.ledger.nat], Tags=tag_list(tags))

    # --- teardown ------------------------------------------------------------------------------
    def teardown(self):
        ec2, iam = self.client("ec2"), self.client("iam")
        log = self.report["teardown"]

        def do(what, fn):
            try:
                fn()
                log.append({"what": what, "ok": True})
            except Refused as exc:
                log.append({"what": what, "ok": False, "refused": str(exc)})
            except Exception as exc:  # noqa: BLE001  any failure: recorded, then the teardown or the report
                code = _code(exc)
                gone = code in ("InvalidVpcEndpointId.NotFound", "NatGatewayNotFound", "InvalidSubnetID.NotFound",
                                "InvalidVpcID.NotFound", "NoSuchEntity")
                log.append({"what": what, "ok": gone, "code": code})

        left = [e for e in self.ledger.endpoints.values() if e not in self.ledger.deleted]
        if left:
            def endpoints():
                for e in left:
                    self.guard.check("endpoint", e, self.ledger.vpc)
                ec2.delete_vpc_endpoints(VpcEndpointIds=left)
            do("endpoints", endpoints)
        if self.ledger.nat:
            def nat():
                self.guard.check("nat", self.ledger.nat, self.ledger.vpc)
                ec2.delete_nat_gateway(NatGatewayId=self.ledger.nat)
                self.wait("NAT gateway deleted", lambda: self.nat_state() in ("deleted", "absent"), 900)
            do("nat gateway", nat)
        if self.ledger.endpoints:
            do("endpoints gone", lambda: self.wait("endpoints deleted", self.endpoints_gone, 300))
        if self.ledger.subnet:
            do("subnet", lambda: (self.guard.check("subnet", self.ledger.subnet, self.ledger.vpc),
                                  ec2.delete_subnet(SubnetId=self.ledger.subnet)))
        if self.ledger.vpc:
            do("vpc", lambda: (self.guard.check("vpc", self.ledger.vpc, self.ledger.vpc), ec2.delete_vpc(VpcId=self.ledger.vpc)))
        if self.ledger.role:
            def role():
                for a in iam.list_attached_role_policies(RoleName=self.ledger.role)["AttachedPolicies"]:
                    iam.detach_role_policy(RoleName=self.ledger.role, PolicyArn=a["PolicyArn"])
                for n in iam.list_role_policies(RoleName=self.ledger.role)["PolicyNames"]:
                    iam.delete_role_policy(RoleName=self.ledger.role, PolicyName=n)
                iam.delete_role(RoleName=self.ledger.role)
            do("temporary role", role)
        self.report["inventory_after"] = inv = self.inventory()
        if any(inv.values()) or not all(x["ok"] for x in log):
            self.report["critical"] = True

    def endpoints_gone(self) -> bool:
        r = self.client("ec2").describe_vpc_endpoints(VpcEndpointIds=list(self.ledger.endpoints.values()))
        return all(e["State"].lower() in ("deleted",) for e in r.get("VpcEndpoints", []))

    def inventory(self) -> dict:
        ec2, iam = self.client("ec2"), self.client("iam")
        f = [{"Name": "tag:pdr:deployment-id", "Values": [self.i["deployment"]]}]
        out = {"vpcs": len(ec2.describe_vpcs(Filters=f)["Vpcs"]),
               "subnets": len(ec2.describe_subnets(Filters=f)["Subnets"]),
               "nat_gateways": len([n for n in ec2.describe_nat_gateways(Filters=f)["NatGateways"] if n["State"] != "deleted"])}
        if self.ledger.vpc:
            eps = ec2.describe_vpc_endpoints(Filters=[{"Name": "vpc-id", "Values": [self.ledger.vpc]}])["VpcEndpoints"]
            out["endpoints"] = len([e for e in eps if e["State"].lower() != "deleted"])
        try:
            iam.get_role(RoleName=self.i["role"])
            out["role"] = 1
        except Exception as exc:  # noqa: BLE001  any failure: recorded, then the teardown or the report
            out["role"] = 0 if _code(exc) == "NoSuchEntity" else 1
        return out

    # --- the whole run -------------------------------------------------------------------------
    def execute(self) -> int:
        try:
            self.preflight()
        except Exception as exc:  # noqa: BLE001  any failure: recorded, then the teardown or the report
            self.report["stopped"] = f"preflight: {exc}"
            return 4
        try:
            self.create()
            self.run_cases(self.assume())
        except Exception as exc:  # noqa: BLE001  any failure: recorded, then the teardown or the report
            self.report["stopped"] = f"{type(exc).__name__}: {_code(exc) if hasattr(exc, 'response') else exc}"
        finally:
            self.teardown()
        if self.report["critical"]:
            return 3
        expected = len(cases(self.i, "s3")) * (1 if self.only == "endpoints" else 2) + 1
        if self.report["stopped"] or len(self.report["cases"]) != expected or not all(c["pass"] for c in self.report["cases"]):
            return 2
        return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--confirm", required=True, help="must be F12")
    ap.add_argument("--out", required=True)
    ap.add_argument("--token", default=secrets.token_hex(4))
    ap.add_argument("--max-nat-minutes", type=int, default=30)
    ap.add_argument("--only", choices=SCOPES, default="all",
                    help="endpoints: the seven endpoint cases and the real delete, without a NAT gateway")
    a = ap.parse_args(argv)
    if a.confirm != "F12" or not TOKEN_RE.match(a.token) or not 5 <= a.max_nat_minutes <= 30:
        print("refused: --confirm F12, an 8-hex token and 5 to 30 NAT minutes are required", file=sys.stderr)
        return 4
    if any(k.upper().startswith("AWS_ENDPOINT_URL") and v for k, v in os.environ.items()):
        print("refused: a custom AWS endpoint is set (AWS_ENDPOINT_URL*); never against real AWS", file=sys.stderr)
        return 4
    import boto3
    run = Run(boto3.Session(profile_name=a.profile, region_name=REGION), a.token, datetime.now(UTC).strftime("%m%d%H%M"),
              max_nat_s=a.max_nat_minutes * 60, only=a.only)
    code = run.execute()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "f12-dryrun.json").write_text(json.dumps(run.report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"exit": code, "critical": run.report["critical"], "stopped": run.report["stopped"],
                      "cases": f"{sum(c['pass'] for c in run.report['cases'])}/{len(run.report['cases'])}"}))
    return code


if __name__ == "__main__":
    sys.exit(main())
