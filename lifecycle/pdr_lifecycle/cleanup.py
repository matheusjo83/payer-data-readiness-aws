"""Emergency cleanup of one registered deployment (backlog 0.8-04, document 19, D-76 to D-78).

Stage code shared by `cleanup.yml` (template) and the owner's break-glass session. IAM is the
boundary; everything here is defence in depth and never widens what the role may do.

- `check_inputs`, `check_identity`: the guards every job runs before any other AWS call.
- `assess`: the ownership cross-check (document 19, section 5.3). A resource is eligible only if
  the registry entry, both ownership tags, the campaign state (or, without state, the registry,
  the tags and the name together) and its identifiers all agree, and it is outside the protected
  set. Disagreement is an inconsistency, and inconsistency stops the destructive phase.
- Task definitions (F1): IAM cannot scope `ecs:DeregisterTaskDefinition`, so they are selected
  only by the exact ARN (family and revision) recorded in the campaign state, then checked for
  account, region, name prefix and the deployment's tags. Never by prefix; never without state.
- S3 (D-78): `aws:ResourceTag` is evaluated on general purpose buckets only after ABAC is enabled
  on the bucket (off by default), so bucket tags protect nothing in IAM. A bucket is eligible only
  with registry, tags, name prefix and state together (tags alone never), the state bucket and
  every guardrail name are always protected, and the evidence bucket only after verification.
- `Executor`: every destructive call is preceded by a fencing write to the lease (`intent`) and
  stops at the internal deadline; Terraform runs under a heartbeat that interrupts it on lease
  loss.
- `may_force_unlock`, `verify_evidence`, `update_registry`, `verdict`: sections 5.5, 5.7 and 5.8.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from . import inventory, teardown
from . import lease as leases
from .tags import DEPLOYMENT_KEY, EXPIRES_KEY, PROJECT, PROJECT_KEY, parse_time

REGION = "us-east-1"
ROLE_NAME = "pdr-github-cleanup"
STATE_BUCKET_PREFIX = "pdr-tfstate-"
REGISTRY_KEY = "registry/deployments.json"
LIFECYCLE_KEY = "pdr:lifecycle"
DEPLOYMENT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,62}$")
EXIT = {"clean": 0, "residual": 1, "incomplete": 1, "refused": 2, "inconsistent": 3, "locked": 4}

# Guardrail and shared names: never touched, whatever their tags say.
# pdr-images/: the persistent image registry (A-81), also tagged permanent and denied by IAM.
PROTECTED_NAME = re.compile(r"(^|[/:])(pdr-tfstate-|pdr-watchdog|pdr-guardrails-|pdr-github-|pdr-boundary|pdr-images/)")
# The cleanup never deletes these: AWS services own and release them (document 19, D-77).
NEVER_DELETE = {"network-interface"}
# Kinds created outside Terraform that may be eligible without a state entry (5.3, rule 3).
CLOSED_LIST = {"task", "db-automated-backup", "log-group"}
UNNAMED_EC2 = {"subnet", "security-group", "internet-gateway", "route-table", "vpc-endpoint", "nat-gateway"}

# Terraform resource type -> (inventory kind, attribute that holds the inventory id).
TF_KINDS = {
    "aws_vpc": ("vpc", "id"), "aws_subnet": ("subnet", "id"), "aws_security_group": ("security-group", "id"),
    "aws_internet_gateway": ("internet-gateway", "id"), "aws_route_table": ("route-table", "id"),
    "aws_vpc_endpoint": ("vpc-endpoint", "id"), "aws_eip": ("elastic-ip", "allocation_id"),
    "aws_nat_gateway": ("nat-gateway", "id"), "aws_db_instance": ("db-instance", "identifier"),
    "aws_db_subnet_group": ("db-subnet-group", "name"), "aws_db_parameter_group": ("db-parameter-group", "name"),
    "aws_ecs_cluster": ("cluster", "arn"), "aws_ecs_service": ("service", "id"),
    "aws_ecs_task_definition": ("task-definition", "arn"), "aws_cloudwatch_log_group": ("log-group", "name"),
    "aws_sfn_state_machine": ("state-machine", "name"), "aws_lambda_function": ("function", "function_name"),
    "aws_ecr_repository": ("repository", "name"), "aws_s3_bucket": ("bucket", "bucket"),
    "aws_secretsmanager_secret": ("secret", "name"), "aws_scheduler_schedule_group": ("schedule-group", "name"),
    "aws_lb": ("load-balancer", "arn"), "aws_lb_target_group": ("target-group", "arn"),
    "aws_sqs_queue": ("queue", "name"), "aws_sns_topic": ("topic", "arn"), "aws_kms_key": ("key", "key_id"),
    # Not in the inventory (it lists no IAM): removed by terraform destroy only, and checked in the
    # state after it (roles_left), so a failed destroy can never be audited clean (0.8-70).
    "aws_iam_role": ("role", "name"),
}


class Refused(RuntimeError):
    pass


# --- guards -------------------------------------------------------------------------------------

def check_inputs(deployment_id: str, mode: str, confirm: str, evidence: str, evidence_run_id: str) -> list[str]:
    errors = []
    if not DEPLOYMENT_ID.match(deployment_id or ""):
        errors.append("deployment_id does not match ^[a-z0-9][a-z0-9-]{2,62}$")
    if mode not in ("plan", "execute"):
        errors.append("mode must be plan or execute")
    if mode == "execute" and confirm != deployment_id:
        errors.append("execute needs confirm equal to deployment_id (necessary, never sufficient)")
    if evidence not in ("keep", "delete-verified"):
        errors.append("evidence must be keep or delete-verified")
    if evidence == "delete-verified" and not re.fullmatch(r"[0-9]{1,20}", evidence_run_id or ""):
        errors.append("delete-verified needs evidence_run_id (a numeric run ID)")
    return errors


def check_identity(identity: dict, account: str, role_name: str = ROLE_NAME) -> list[str]:
    """`sts:GetCallerIdentity` must name the assumed cleanup role in the expected account. The
    messages never contain the account or the ARN."""
    arn, errors = identity.get("Arn", ""), []
    if not account or identity.get("Account") != account:
        errors.append("the caller's account is not the expected account")
    m = re.fullmatch(r"arn:aws:sts::" r"(\d{12}):assumed-role/([\w+=,.@-]+)/[\w+=,.@-]+", arn)
    if not m or m.group(2) != role_name or m.group(1) != identity.get("Account"):
        errors.append(f"the caller is not an assumed session of {role_name}")
    return errors


def find_state_bucket(s3) -> str:
    names = [b["Name"] for b in s3.list_buckets().get("Buckets", []) if b["Name"].startswith(STATE_BUCKET_PREFIX)]
    if len(names) != 1:
        raise Refused(f"expected exactly one {STATE_BUCKET_PREFIX}* bucket, found {len(names)}")
    return names[0]


@dataclass(frozen=True)
class Entry:
    deployment_id: str
    region: str
    name_prefix: str
    expires_at: dt.datetime
    status: str


def registry_entry(doc: dict, deployment_id: str) -> Entry:
    matches = [d for d in doc.get("deployments", []) if d.get("deployment_id") == deployment_id]
    if len(matches) != 1:
        raise Refused(f"the registry has {len(matches)} entries for this deployment (exactly one required)")
    d = matches[0]
    exp = parse_time(d.get("expires_at"))
    if d.get("project") != PROJECT or d.get("region") != REGION or exp is None or not d.get("name_prefix"):
        raise Refused("the registry entry is not a valid entry of this project in us-east-1")
    if not str(d["name_prefix"]).startswith("pdr-") or PROTECTED_NAME.search(d["name_prefix"]):
        raise Refused("the registry entry's name prefix is not a campaign prefix")
    return Entry(deployment_id, d["region"], d["name_prefix"], exp, d.get("status", "active"))


# --- campaign state ------------------------------------------------------------------------------

@dataclass(frozen=True)
class StateItem:
    kind: str
    id: str
    address: str
    tags: tuple = ()
    arn: str | None = None

    def tag_dict(self) -> dict:
        return dict(self.tags)


def parse_state(text: str) -> list[StateItem]:
    doc = json.loads(text)
    if doc.get("version") != 4:
        raise Refused("unsupported Terraform state version")
    out = []
    for r in doc.get("resources", []):
        if r.get("mode") != "managed" or r.get("type") not in TF_KINDS:
            continue
        kind, idk = TF_KINDS[r["type"]]
        for inst in r.get("instances", []):
            a = inst.get("attributes") or {}
            ident = a.get(idk) or a.get("id")
            if not ident:
                continue
            addr = f"{r.get('module', '')}.{r['type']}.{r['name']}".lstrip(".")
            tags = tuple(sorted((a.get("tags_all") or a.get("tags") or {}).items()))
            out.append(StateItem(kind, str(ident), addr, tags, a.get("arn")))
    return out


def roles_left(state: list[StateItem] | None) -> list[dict]:
    """IAM roles still in the campaign state after the destroy: residual (0.8-70).

    The inventory lists no IAM and the sweep removes no role, so only terraform destroy removes
    them, from AWS and from the state together. After a failed destroy the sweep could remove every
    listed resource and the audit find nothing while the campaign roles stayed (cleanup execute
    49459007598). A role left in the state is residual until a destroy succeeds; no AWS call."""
    return [{"service": "iam", "kind": "role", "id": item.id, "address": item.address,
             "state": "in the Terraform state: removed only by terraform destroy"}
            for item in state or [] if item.kind == "role"]

# --- cross-check ---------------------------------------------------------------------------------

@dataclass
class Assessment:
    eligible: list = field(default_factory=list)  # inventory.Resource
    task_definitions: list = field(default_factory=list)  # ARNs, F1-checked
    retained: list = field(default_factory=list)  # (summary, reason)
    waits: list = field(default_factory=list)  # (summary, reason): released by AWS services
    inconsistencies: list = field(default_factory=list)
    state_present: bool = False

    def keys(self) -> list[str]:
        return sorted([r.key() for r in self.eligible] + [f"ecs:task-definition:{a}" for a in self.task_definitions])


def _arn_parts(value: str) -> tuple[str, str] | None:
    m = re.match(r"arn:aws:[a-z0-9-]+:([a-z0-9-]*):(\d{12})?:", value or "")
    return (m.group(1), m.group(2) or "") if m else None


def _name_of(r: inventory.Resource) -> str:
    if r.kind in ("cluster", "service"):
        return r.id.rsplit("/", 1)[-1]
    if r.kind == "task":
        return str(r.attrs.get("cluster", "")).rsplit("/", 1)[-1]
    if r.kind == "topic":
        return r.id.rsplit(":", 1)[-1]
    if r.kind == "db-automated-backup":
        return r.attrs.get("instance", "")
    return r.id


# A master secret RDS creates for an instance (manage_master_user_password): its name is RDS's, not
# the deployment's. Accepted only with the association proven both ways (C1 rc.3 cycle 1).
RDS_SECRET_NAME = re.compile(r"^rds!(db|cluster)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def rds_managed_secret(r: inventory.Resource, resources: list, prefix: str) -> str | None:
    """None when `r` is proven to be the master secret RDS manages for one of the deployment's
    instances; otherwise why not. Proof: RDS's name form, owning service `rds` (the API field and
    AWS's reserved tag), the reserved `aws:rds:primaryDBInstanceArn` naming an instance in this
    deployment's inventory that is named for the deployment, and that instance naming this secret's
    ARN as its master secret. The name alone, or tags alone, prove nothing."""
    if r.kind != "secret" or not RDS_SECRET_NAME.match(r.id):
        return "not an RDS-managed secret name"
    if r.attrs.get("owning_service") != "rds" or r.tags.get("aws:secretsmanager:owningService") != "rds":
        return "not owned by RDS"
    primary = r.tags.get("aws:rds:primaryDBInstanceArn")
    dbs = [d for d in resources if d.kind == "db-instance" and primary and d.attrs.get("arn") == primary]
    if len(dbs) != 1:
        return "its RDS instance is not one of the deployment's"
    if not _named_ok(dbs[0], prefix):
        return "its RDS instance is not named for the deployment"
    if not r.attrs.get("arn") or dbs[0].attrs.get("master_secret_arn") != r.attrs["arn"]:
        return "the instance does not name it as its master secret"
    return None


def _named_ok(r: inventory.Resource, prefix: str) -> bool:
    name = _name_of(r)
    if r.kind == "log-group":
        return name.startswith((f"/pdr/{prefix}/", f"/aws/lambda/{prefix}-", f"/aws/ecs/{prefix}", f"/ecs/{prefix}"))
    return name == prefix or name.startswith((prefix + "-", prefix + "/"))


# F-12: the removals of these kinds carry no ec2:Vpc key, so IAM cannot keep them out of a default
# VPC; their VPC must be known before anything may act on them.
VPC_BOUND = frozenset({"nat-gateway", "vpc-endpoint"})


def protected_reason(r: inventory.Resource, state_bucket: str, default_vpcs: set | None) -> str | None:
    """Why `r` must be kept, or None. `default_vpcs` None means the default VPCs are unknown."""
    if r.tags.get(LIFECYCLE_KEY) == "permanent":
        return "pdr:lifecycle = permanent (D2)"
    name = _name_of(r)
    if r.kind == "bucket" and (name == state_bucket or name.startswith(STATE_BUCKET_PREFIX)):
        return "the state bucket (registry, leases, Terraform state)"
    if PROTECTED_NAME.search(name):
        return "a guardrail or shared resource name"
    if default_vpcs is None and (r.kind == "vpc" or r.kind in VPC_BOUND or r.attrs.get("vpc_id")):
        return "the default VPCs are unknown (fail closed)"
    if r.kind in VPC_BOUND and not r.attrs.get("vpc_id"):
        return "its VPC is unknown (F-12, fail closed)"
    if r.kind == "vpc" and (r.id in default_vpcs or r.attrs.get("is_default")):
        return "a default VPC (D1)"
    if r.attrs.get("vpc_id") in default_vpcs:
        return "inside a default VPC (D1)"
    return None


def is_evidence_bucket(r: inventory.Resource, prefix: str) -> bool:
    return r.kind == "bucket" and (r.tags.get("pdr:bucket") == "evidence" or r.id.startswith(f"{prefix}-ev-"))


def assess(entry: Entry, inv: inventory.Inventory, state: list[StateItem] | None, account: str,
           default_vpcs: set, state_bucket: str, probe: Callable[[StateItem], bool | None],
           describe_task_definition: Callable[[str], dict | None]) -> Assessment:
    """Section 5.3. `probe(item)` says whether a state resource still exists (None: unknown);
    `describe_task_definition(arn)` returns the task definition with its tags, or None."""
    a = Assessment(state_present=state is not None)
    if inv.errors:
        a.inconsistencies += [f"listing error in {svc}: the eligible set cannot be trusted" for svc in sorted(inv.errors)]
    by_key = {(s.kind, s.id) for s in state or []}
    state_ids = {s.id for s in state or []}
    expires = entry.expires_at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    vpcs = set()  # eligible VPCs, for unnamed EC2 resources
    for r in inv.resources:
        if r.kind == "vpc" and not protected_reason(r, state_bucket, default_vpcs):
            in_state = (r.kind, r.id) in by_key
            named = str(r.tags.get("Name", "")).startswith(entry.name_prefix)
            if in_state or (state is None and named):
                vpcs.add(r.id)

    for r in inv.resources:
        s = r.summary()
        if r.state in teardown.GONE:
            a.waits.append((s, "deletion already in progress or done"))
            continue
        # an automated backup cannot be tagged: the inventory matches it by its instance's name
        if (r.tags.get(PROJECT_KEY) != PROJECT or r.tags.get(DEPLOYMENT_KEY) != entry.deployment_id) \
                and r.kind != "db-automated-backup":
            a.inconsistencies.append(f"{r.key()}: ownership tags do not match")
            continue
        tag_exp = r.tags.get(EXPIRES_KEY)
        if tag_exp is not None and tag_exp != expires:
            a.inconsistencies.append(f"{r.key()}: pdr:expires-at differs from the registry")
            continue
        why = protected_reason(r, state_bucket, default_vpcs)
        if why:
            a.retained.append((s, why))
            continue
        if r.kind in NEVER_DELETE:
            a.waits.append((s, "service-managed network interface: released by its service, never deleted here"))
            continue
        parts = _arn_parts(r.attrs.get("arn") or (r.id if r.id.startswith("arn:") else ""))
        if parts and (parts[0] not in ("", REGION) or (parts[1] and parts[1] != account)):
            a.inconsistencies.append(f"{r.key()}: account or region of the ARN is not this campaign's")
            continue
        if r.kind == "secret" and not _named_ok(r, entry.name_prefix):
            why = rds_managed_secret(r, inv.resources, entry.name_prefix)
            if why is None:  # removed by RDS with its instance; never deleted here
                a.waits.append((s, "RDS-managed master secret of a deployment instance: removed by RDS with it"))
            else:
                a.inconsistencies.append(f"{r.key()}: name does not start with the registry's prefix ({why})")
            continue
        unnamed = r.kind in UNNAMED_EC2 or r.kind in ("vpc", "elastic-ip")
        if unnamed:
            if r.kind != "vpc" and r.kind != "elastic-ip" and r.attrs.get("vpc_id") not in vpcs:
                a.inconsistencies.append(f"{r.key()}: not inside an eligible VPC of the deployment")
                continue
            if not str(r.tags.get("Name", "")).startswith(entry.name_prefix):
                a.inconsistencies.append(f"{r.key()}: Name tag does not start with the registry's prefix")
                continue
        elif not _named_ok(r, entry.name_prefix):
            a.inconsistencies.append(f"{r.key()}: name does not start with the registry's prefix")
            continue
        # ADR 0015 S-1: a retained evidence bucket leaves the state before terraform destroy; it has
        # passed the ownership, account, region and name checks above like any other resource.
        if state is not None and (r.kind, r.id) not in by_key and r.id not in state_ids \
                and r.kind not in CLOSED_LIST and not is_evidence_bucket(r, entry.name_prefix):
            a.inconsistencies.append(f"{r.key()}: tagged, but absent from the state and the closed list")
            continue
        a.eligible.append(r)

    if entry.status == "audited-clean" and [r for r in a.eligible if not is_evidence_bucket(r, entry.name_prefix)]:
        a.inconsistencies.append("the registry says audited-clean, yet eligible resources exist")
    if state is not None:
        listed = {(r.kind, r.id) for r in inv.resources}
        for item in state:
            if item.kind in ("task-definition", "role"):  # roles: terraform destroy, then roles_left
                continue
            if (item.kind, item.id) in listed or any(r.id == item.id for r in inv.resources):
                continue
            exists = probe(item)
            if exists is True:
                a.inconsistencies.append(f"{item.address}: in the state but not tagged for this deployment")
            elif exists is None:
                a.inconsistencies.append(f"{item.address}: existence could not be verified")
        for item in (i for i in state if i.kind == "task-definition"):
            problem = _task_definition_problem(item, entry, account, describe_task_definition)
            if problem == "gone":
                continue
            if problem:
                a.inconsistencies.append(f"{item.address}: {problem}")
            else:
                a.task_definitions.append(item.id)
    return a


TD_ARN = re.compile(r"^arn:aws:ecs:(?P<region>[a-z0-9-]+):(?P<account>\d{12}):task-definition/"
                    r"(?P<family>[A-Za-z0-9_-]{1,255}):(?P<revision>[1-9][0-9]*)$")


def _task_definition_problem(item: StateItem, entry: Entry, account: str,
                             describe: Callable[[str], dict | None]) -> str | None:
    """F1: exact ARN from the state, then account, region, family prefix, revision and tags."""
    m = TD_ARN.match(item.id)
    if not m:
        return "task definition ARN is not an exact family:revision ARN"
    if m["region"] != REGION or m["account"] != account:
        return "task definition ARN names another account or region"
    if not (m["family"] == entry.name_prefix or m["family"].startswith(entry.name_prefix + "-")):
        return "task definition family does not start with the registry's prefix"
    td = describe(item.id)
    if td is None:
        return "gone"
    got = td.get("taskDefinition", {})
    if got.get("taskDefinitionArn") != item.id or got.get("family") != m["family"] or \
            str(got.get("revision")) != m["revision"]:
        return "task definition returned by ECS does not match the state's ARN, family and revision"
    tags = {t.get("key"): t.get("value") for t in td.get("tags", [])}
    if tags.get(PROJECT_KEY) != PROJECT or tags.get(DEPLOYMENT_KEY) != entry.deployment_id:
        return "task definition is not tagged for this deployment"
    if tags.get(LIFECYCLE_KEY) == "permanent":
        return "task definition is marked permanent"
    return None


def plan_document(entry: Entry, a: Assessment, now: dt.datetime, hourly_usd: float | None) -> dict:
    keys = a.keys()
    return {"deployment_id": entry.deployment_id, "generated_at": now.isoformat(), "state_present": a.state_present,
            "eligible": keys, "digest": hashlib.sha256("\n".join(keys).encode()).hexdigest(),
            "retained": [{"resource": s, "reason": why} for s, why in a.retained],
            "waits": [{"resource": s, "reason": why} for s, why in a.waits],
            "inconsistencies": list(a.inconsistencies), "hourly_cost_usd_estimate": hourly_usd}


ACCOUNT_IN_KEY = re.compile(r"(?<![0-9])[0-9]{12}(?![0-9])")


def _key_hash(salt: str, key: str) -> str:
    """A key's keyed hash, with the account ID replaced first (0.8-53). GitHub prints each step's
    environment, so the salt is in the public run logs: the hash then confirms only what is public
    already (names derived from the deployment ID), never the account ID."""
    return _keyed(salt, ACCOUNT_IN_KEY.sub("<account>", key))


def _keyed(salt: str, key: str) -> str:
    return hmac.new(bytes.fromhex(salt), key.encode(), hashlib.sha256).hexdigest()


def handoff(plan: dict, salt: str) -> dict:
    """What the plan job may publish as an artifact: keyed hashes of the eligible keys, no
    identifier. The salt travels only as a job output, never in an artifact or a log, so the
    hashes cannot be tested against guessed ARNs (the account ID has only 10^12 values)."""
    if not re.fullmatch(r"[0-9a-f]{64}", salt or ""):
        raise ValueError("salt must be 32 random bytes in hex")
    return {"deployment_id": plan["deployment_id"], "generated_at": plan["generated_at"],
            "eligible_count": len(plan["eligible"]), "hashes": sorted(_key_hash(salt, k) for k in plan["eligible"]),
            "check": _keyed(salt, plan["digest"])}


def compare_with_plan(plan: dict, a: Assessment, salt: str | None = None) -> list[str]:
    """Time-of-check protection: execute never acts on anything the plan did not list. Takes the
    full plan (break-glass, local) or the published handoff with its salt (`cleanup.yml`)."""
    keys = a.keys()
    if "eligible" in plan:
        if hashlib.sha256("\n".join(plan["eligible"]).encode()).hexdigest() != plan["digest"]:
            return ["the plan artifact does not match its digest"]
        return [f"not in the plan: {k}" for k in sorted(set(keys) - set(plan["eligible"]))]
    if not salt or not re.fullmatch(r"[0-9a-f]{64}", salt) or not isinstance(plan.get("hashes"), list):
        return ["the plan handoff cannot be checked without its salt"]
    # An empty list is a valid plan (nothing eligible; recovery of a deployment that created
    # nothing, run 49171278579). It must still agree with its count, and with its check under
    # this salt, since no hash can show that the salt is the plan job's.
    if plan.get("eligible_count") != len(plan["hashes"]):
        return ["the plan handoff does not match its eligible count"]
    if not plan["hashes"] and plan.get("check") != _keyed(salt, hashlib.sha256(b"").hexdigest()):
        return ["the plan handoff was not made with this salt"]
    allowed = set(plan["hashes"])
    return [f"not in the plan: {k}" for k in keys if _key_hash(salt, k) not in allowed]


def allowed_keys(plan: dict, a: Assessment, salt: str | None = None) -> set:
    if "eligible" in plan:
        return set(plan["eligible"])
    # The Assessment's keys, not the Assessment (not iterable): the keyed path (cleanup.yml) raised
    # TypeError for any non-empty plan until the empty-plan recovery exercised it (run 49171278579).
    # A named list, because Ruff's SIM118 reads `in a.keys()` as a dict and would drop `.keys()`.
    keys = a.keys()
    return {k for k in keys if salt and _key_hash(salt, k) in set(plan.get("hashes", []))}


# --- Terraform lock (5.5) -------------------------------------------------------------------------

def may_force_unlock(lease_held: bool, other_runs: list, read1: dict | None, read2: dict | None,
                     now: dt.datetime, min_age_s: int = 3600) -> tuple[bool, list[str]]:
    reasons = []
    if not lease_held:
        reasons.append("this run does not hold the lease")
    if other_runs:
        reasons.append(f"{len(other_runs)} campaign or cleanup run(s) in progress")
    if not read1 or not read2:
        reasons.append("the lock could not be read twice")
    elif read1 != read2:
        reasons.append("the lock changed between the two reads")
    else:
        created = parse_time(read1.get("Created"))
        if created is None or (now - created).total_seconds() < min_age_s:
            reasons.append("the lock is younger than 60 minutes (age alone is never enough)")
    return not reasons, reasons


# --- evidence bucket (5.7) ------------------------------------------------------------------------

def bucket_is_empty(s3, bucket: str) -> bool:
    """No object version and no delete marker (ADR 0015 S-1: an empty evidence bucket holds nothing
    to keep). A listing error raises: the caller then keeps the bucket."""
    page = s3.list_object_versions(Bucket=bucket, MaxKeys=1)
    return not page.get("Versions") and not page.get("DeleteMarkers")


def bucket_exists(s3, bucket: str) -> bool:
    """Observed existence of a bucket (ADR 0015 S-1). Only "not found" means gone; any other error
    counts as present, so a bucket is never reported gone without evidence."""
    try:
        s3.head_bucket(Bucket=bucket)
        return True
    except s3.exceptions.ClientError as exc:
        return exc.response.get("Error", {}).get("Code") not in ("404", "NoSuchBucket", "NotFound")


def verify_evidence(s3, bucket: str, sums_text: str | None) -> list[str]:
    """Every object of the bucket must be in SHA256SUMS with the same digest, and every listed
    file present. An empty list means verified."""
    if not sums_text:
        return ["no SHA256SUMS from the campaign artifact"]
    expected = {}
    for line in sums_text.splitlines():
        if line.strip():
            digest, name = line.split(None, 1)
            expected[name.strip().lstrip("*").removeprefix("./")] = digest
    problems, seen = [], set()
    for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
        for o in page.get("Versions", []):
            if not o["Key"].startswith("evidence/"):
                problems.append(f"{o['Key']}: outside evidence/, not covered by SHA256SUMS")
                continue
            name = o["Key"].removeprefix("evidence/")
            seen.add(name)
            if name == "SHA256SUMS":
                continue
            got = hashlib.sha256(s3.get_object(Bucket=bucket, Key=o["Key"], VersionId=o["VersionId"])["Body"].read()
                                 ).hexdigest()
            if expected.get(name) != got:
                problems.append(f"{name}: checksum differs or not listed")
    problems += [f"{n}: listed but absent from the bucket" for n in sorted(set(expected) - seen)]
    return problems


# --- execute ---------------------------------------------------------------------------------------

class DeadlineReached(RuntimeError):
    pass


@dataclass
class Journal:
    actions: list = field(default_factory=list)
    failures: dict = field(default_factory=dict)
    in_flight: list = field(default_factory=list)  # asynchronous deletions started, not yet confirmed

    def as_dict(self) -> dict:
        return {"actions": self.actions, "failures": self.failures, "in_flight": self.in_flight}


ASYNC_KINDS = {"db-instance", "nat-gateway", "vpc-endpoint", "task", "cluster", "load-balancer"}


class Executor:
    """Destructive steps under the lease. `deadline` is a monotonic time after which no new
    deletion starts; `min_validity_s` is the lease validity each call must leave."""

    def __init__(self, session, lease: leases.Lease, deadline: float, min_validity_s: float = 60,
                 monotonic: Callable[[], float] = time.monotonic, region: str = REGION):
        self.session, self.lease, self.deadline, self.min_validity_s = session, lease, deadline, min_validity_s
        self.monotonic, self.region, self.journal = monotonic, region, Journal()

    def _guard(self, what: str) -> None:
        if self.monotonic() >= self.deadline:
            raise DeadlineReached(f"internal deadline reached before {what}")
        self.lease.intent(what, self.min_validity_s)  # raises LeaseLost / LeaseUnavailable

    def stop_work(self, eligible: list) -> None:
        sfn = self.session.client("stepfunctions", region_name=self.region)
        ecs = self.session.client("ecs", region_name=self.region)
        for r in eligible:
            if r.kind == "state-machine" and r.attrs.get("running_executions"):
                for ex in sfn.list_executions(stateMachineArn=r.attrs["arn"], statusFilter="RUNNING")["executions"]:
                    self._guard(f"states:StopExecution {ex['executionArn']}")
                    sfn.stop_execution(executionArn=ex["executionArn"], cause="pdr cleanup")
                    self.journal.actions.append({"action": "StopExecution", "id": ex["executionArn"]})
            if r.kind == "task" and r.state not in teardown.GONE:
                self._guard(f"ecs:StopTask {r.id}")
                ecs.stop_task(cluster=r.attrs["cluster"], task=r.id, reason="pdr cleanup")
                self.journal.actions.append({"action": "StopTask", "id": r.id})
                if r.key() not in self.journal.in_flight:
                    self.journal.in_flight.append(r.key())

    def destroy(self, run: Callable[[Callable[[], None]], dict], heartbeat_s: float) -> dict:
        """`run(register_interrupt)` runs Terraform and returns its result; the heartbeat calls the
        registered interrupt when the lease is lost."""
        self._guard("terraform destroy")
        holder: dict = {}

        def on_lost(reason: str):
            holder["lost"] = reason
            if holder.get("interrupt"):
                holder["interrupt"]()

        with leases.Heartbeat(self.lease, heartbeat_s, on_lost) as hb:
            result = run(lambda f: holder.__setitem__("interrupt", f))
        result["lease_lost"] = holder.get("lost") or hb.lost_reason
        self.journal.actions.append({"action": "terraform destroy", "exit": result.get("exit"),
                                     "lease_lost": result["lease_lost"]})
        return result

    def delete(self, r: inventory.Resource) -> None:
        self._guard(f"delete {r.key()}")
        try:
            teardown._delete(self.session, self.region, r)
        except Exception as exc:
            code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
            if "NotFound" in code or "DoesNotExist" in code or code.startswith("NoSuch"):
                self.journal.actions.append({"action": "delete", "id": r.key(), "result": "already gone"})
                return
            raise
        self.journal.actions.append({"action": "delete", "id": r.key()})
        if r.kind in ASYNC_KINDS and r.key() not in self.journal.in_flight:
            self.journal.in_flight.append(r.key())

    def delete_task_definition(self, arn: str) -> None:
        ecs = self.session.client("ecs", region_name=self.region)
        self._guard(f"ecs:DeregisterTaskDefinition {arn}")
        status = ecs.describe_task_definition(taskDefinition=arn)["taskDefinition"].get("status")
        if status == "ACTIVE":
            ecs.deregister_task_definition(taskDefinition=arn)
        self._guard(f"ecs:DeleteTaskDefinitions {arn}")
        if hasattr(ecs, "delete_task_definitions"):
            ecs.delete_task_definitions(taskDefinitions=[arn])
        self.journal.actions.append({"action": "deregister and delete task definition", "id": arn})

    def sweep(self, eligible: list, allowed: set, refresh: Callable[[], list], passes: int = 3) -> None:
        """Delete the eligible set in dependency order; later passes see only what is still
        listed AND was in the plan (`allowed`)."""
        pending = list(eligible)
        for n in range(passes):
            pending = [r for r in pending if r.state not in teardown.GONE and r.kind not in NEVER_DELETE]
            pending.sort(key=lambda r: teardown.SWEEP_ORDER.index(r.kind) if r.kind in teardown.SWEEP_ORDER
                         else len(teardown.SWEEP_ORDER))
            for r in pending:
                if r.key() not in allowed:
                    continue
                try:
                    self.delete(r)
                    self.journal.failures.pop(r.key(), None)
                except (leases.LeaseLost, leases.LeaseUnavailable, DeadlineReached):
                    raise
                except Exception as exc:  # noqa: BLE001  (retried next pass, reported if it persists)
                    self.journal.failures[r.key()] = f"{type(exc).__name__}: {exc}"[:300]
            if n < passes - 1:
                pending = [r for r in refresh() if r.key() in allowed]
                if not pending:
                    break
        # A failure counts only if the resource is still there (an automated backup goes with its
        # instance after the attempt on it failed).
        remaining = {r.key() for r in refresh() if r.state not in teardown.GONE}
        self.journal.failures = {k: v for k, v in self.journal.failures.items() if k in remaining}


def backend_args(bucket: str, deployment_id: str) -> list[str]:
    return [f"-backend-config=bucket={bucket}", f"-backend-config=key=campaigns/{deployment_id}.tfstate",
            f"-backend-config=region={REGION}", "-backend-config=use_lockfile=true", "-backend-config=encrypt=true"]


def terraform_init(root: str, bucket: str, deployment_id: str, terraform: str = "terraform") -> dict:
    cmd = [terraform, f"-chdir={root}", "init", "-input=false", "-no-color", "-reconfigure",
           *backend_args(bucket, deployment_id)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return {"exit": r.returncode, "stderr_tail": r.stderr[-2000:]}


# ADR 0015 S-1: the Terraform addresses of the evidence bucket (modules/s3, for_each key "evidence").
EVIDENCE_ADDRESS = re.compile(r'^module\.s3\.aws_s3_bucket[a-z_]*\.this\["evidence"\]$')


def evidence_addresses(state_list_output: str) -> list[str]:
    return [a for a in state_list_output.split() if EVIDENCE_ADDRESS.match(a)]


def terraform_retain_evidence(root: str, terraform: str = "terraform") -> dict:
    """Take the evidence bucket and its configuration out of the campaign state, so that terraform
    destroy (force_destroy in experiment profiles) keeps it. The caller stops before the destroy
    unless "exit" is 0 and "removed" is not empty."""
    listed = subprocess.run([terraform, f"-chdir={root}", "state", "list", "-no-color"], capture_output=True, text=True)
    addresses = evidence_addresses(listed.stdout) if listed.returncode == 0 else []
    if not addresses:
        return {"exit": listed.returncode or 1, "removed": [], "stderr_tail": listed.stderr[-2000:]}
    r = subprocess.run([terraform, f"-chdir={root}", "state", "rm", "-no-color", "-lock-timeout=5m", *addresses],
                       capture_output=True, text=True)
    return {"exit": r.returncode, "removed": addresses if r.returncode == 0 else [], "stderr_tail": r.stderr[-2000:]}


def terraform_force_unlock(root: str, lock_id: str, terraform: str = "terraform") -> dict:
    r = subprocess.run([terraform, f"-chdir={root}", "force-unlock", "-force", lock_id], capture_output=True, text=True)
    return {"exit": r.returncode, "stderr_tail": r.stderr[-2000:]}


def read_lock(s3, bucket: str, deployment_id: str) -> dict | None:
    """The S3-native Terraform lock (`use_lockfile`), with its ETag: None when absent."""
    try:
        got = s3.get_object(Bucket=bucket, Key=f"campaigns/{deployment_id}.tfstate.tflock")
    except Exception as exc:
        if isinstance(leases.S3Store._classify(exc), leases.NotFound):
            return None
        raise
    return {**json.loads(got["Body"].read()), "ETag": got["ETag"]}


def terraform_runner(root: str, var_file: str, terraform: str = "terraform", lock_timeout: str = "10m",
                     grace_s: int = 60) -> Callable[[Callable[[Callable[[], None]], None]], dict]:
    """`terraform destroy` with an interrupt hook: SIGINT first (Terraform stops starting new
    operations and waits for the ones in flight), SIGTERM after `grace_s`."""
    def run(register):
        cmd = [terraform, f"-chdir={root}", "destroy", "-auto-approve", "-input=false", "-no-color",
               f"-lock-timeout={lock_timeout}", f"-var-file={var_file}"]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

        def interrupt():
            if p.poll() is None:
                p.send_signal(signal.SIGINT)
                try:
                    p.wait(grace_s)
                except subprocess.TimeoutExpired:
                    p.terminate()
        register(interrupt)
        out, err = p.communicate()
        return {"command": cmd[1:], "exit": p.returncode, "stdout_tail": out[-4000:], "stderr_tail": err[-4000:]}
    return run


# --- registry and verdict (5.8) ---------------------------------------------------------------------

STATUS_ORDER = ("active", "destroyed", "audited-clean")
AUDIT_FAILED = "audit-failed"  # A-78: the independent audit did not confirm the destroy job's audited-clean


def transition_allowed(cur: str, new: str) -> bool:
    """Forward only along active -> destroyed -> audited-clean, so a late verify of an older run
    never turns audited-clean back into destroyed. One demotion exists (A-78): audited-clean ->
    audit-failed, written when the independent audit finds a residual or cannot conclude. From
    audit-failed the cleanup's verify moves the entry on (destroyed or audited-clean) again."""
    if new == AUDIT_FAILED:
        return cur == "audited-clean"
    if cur == AUDIT_FAILED:
        return new in ("destroyed", "audited-clean")
    return cur in STATUS_ORDER and new in STATUS_ORDER and STATUS_ORDER.index(new) > STATUS_ORDER.index(cur)


def update_registry(s3, bucket: str, deployment_id: str, status: str, attempts: int = 3, *, by: str = "",
                    reason: str = "", at: dt.datetime | None = None) -> str:
    """Change only the target entry's status, with If-Match, and append the transition to the
    entry's `history` (earlier states are never erased). Never removes an entry or changes another
    field. Works on the raw document, so entries this code does not understand survive."""
    if status not in (*STATUS_ORDER, AUDIT_FAILED):
        raise Refused(f"unknown registry status {status!r}")
    for _ in range(attempts):
        got = s3.get_object(Bucket=bucket, Key=REGISTRY_KEY)
        etag, doc = got["ETag"], json.loads(got["Body"].read())
        entries = [d for d in doc.get("deployments", []) if d.get("deployment_id") == deployment_id]
        if len(entries) != 1:
            raise Refused("registry entry missing or duplicated at update time")
        cur = entries[0].get("status", "active")
        if cur == status or not transition_allowed(cur, status):
            return "unchanged"
        entries[0]["status"] = status
        when = (at or dt.datetime.now(dt.UTC)).astimezone(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        entries[0].setdefault("history", []).append({"from": cur, "to": status, "at": when, "by": by[:120],
                                                     "reason": reason[:300]})
        try:
            s3.put_object(Bucket=bucket, Key=REGISTRY_KEY, Body=(json.dumps(doc, indent=2) + "\n").encode(),
                          IfMatch=etag, ContentType="application/json")
            return "updated"
        except Exception as exc:
            if isinstance(leases.S3Store._classify(exc), leases.PreconditionFailed):
                continue  # someone else wrote the registry: read again
            raise
    raise Refused("the registry changed on every attempt")


def verdict(refused: bool, inconsistent: bool, locked: bool, audit: dict | None, failures: dict) -> str:
    if refused:
        return "refused"
    if inconsistent:
        return "inconsistent"
    if locked:
        return "locked"
    if audit is None or audit.get("listing_errors"):
        return "incomplete"
    if audit.get("residual") or failures:
        return "residual"
    return "clean"
