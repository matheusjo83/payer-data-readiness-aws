"""The fake cloud (D-39): a campaign's resources created directly in moto, never AWS.

`deploy` stands in for `terraform apply` of the campaign root in the lifecycle simulation: the
same kinds and tags as the Terraform modules (no NAT gateway, ADR 0004; interface endpoints;
RDS; ECS cluster and Fargate tasks; S3 buckets; log groups; state machines; a secret).
`plant_foreign` adds what the controls must never touch: untagged resources, another project's,
and another deployment of this project.

Refuses to run unless every client points at a local endpoint (AWS_ENDPOINT_URL on 127.0.0.1 or
localhost) or moto's in-process mock is active: it cannot create anything in AWS.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import zipfile

from .tags import DEPLOYMENT_KEY, EXPIRES_KEY, PROJECT, PROJECT_KEY

FAKE_ACCOUNT_HINT = "moto"


def assert_fake(session) -> None:
    endpoint = os.environ.get("AWS_ENDPOINT_URL", "")
    in_process = os.environ.get("PDR_FAKE_CLOUD") == "moto-in-process"
    local = endpoint.startswith(("http://127.0.0.1:", "http://localhost:"))
    if not (local or in_process):
        raise RuntimeError("fake cloud: AWS_ENDPOINT_URL must be a local emulator (moto); refusing to create resources")


def hold_tasks_running(session) -> None:
    """moto advances an ECS task's status on every describe call by default; hold tasks in
    RUNNING until they are stopped, as Fargate does."""
    transition = {"progression": "manual", "times": 10**9}
    endpoint = os.environ.get("AWS_ENDPOINT_URL", "")
    if os.environ.get("PDR_FAKE_CLOUD") == "moto-in-process":
        from moto.moto_api import state_manager
        state_manager.set_transition(model_name="ecs::task", transition=transition)
    elif endpoint:
        import urllib.request
        req = urllib.request.Request(f"{endpoint}/moto-api/state-manager/set-transition", method="POST",
                                     data=json.dumps({"model_name": "ecs::task", "transition": transition}).encode())
        urllib.request.urlopen(req, timeout=10).read()


def campaign_tags(deployment_id: str, expires_at: dt.datetime, prefix: str) -> dict:
    return {PROJECT_KEY: PROJECT, DEPLOYMENT_KEY: deployment_id,
            EXPIRES_KEY: expires_at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "pdr:environment": "sim", "pdr:managed-by": "lifecycle-simulation", "Name": prefix}


def _kv(tags: dict) -> list[dict]:
    return [{"Key": k, "Value": v} for k, v in tags.items()]


def _kvl(tags: dict) -> list[dict]:
    return [{"key": k, "value": v} for k, v in tags.items()]


def deploy(session, region: str, deployment_id: str, prefix: str, expires_at: dt.datetime,
           tasks: int = 2, with_alb: bool = False, rds_class: str = "db.t4g.medium") -> dict:
    """Create one campaign's resources; returns their identifiers."""
    assert_fake(session)
    hold_tasks_running(session)
    tags = campaign_tags(deployment_id, expires_at, prefix)
    c = lambda n: session.client(n, region_name=region)
    ec2, out = c("ec2"), {}
    vpc = ec2.create_vpc(CidrBlock="10.40.0.0/16", TagSpecifications=[{"ResourceType": "vpc", "Tags": _kv(tags)}])["Vpc"]["VpcId"]
    subnets = [ec2.create_subnet(VpcId=vpc, CidrBlock=f"10.40.{i}.0/24", AvailabilityZone=f"{region}{z}",
                                 TagSpecifications=[{"ResourceType": "subnet", "Tags": _kv(tags)}])["Subnet"]["SubnetId"]
               for i, z in ((1, "a"), (2, "b"))]
    sg = ec2.create_security_group(GroupName=f"{prefix}-tasks", Description="tasks", VpcId=vpc,
                                   TagSpecifications=[{"ResourceType": "security-group", "Tags": _kv(tags)}])["GroupId"]
    endpoints = [ec2.create_vpc_endpoint(VpcId=vpc, ServiceName=f"com.amazonaws.{region}.{svc}", VpcEndpointType="Interface",
                                         SubnetIds=subnets, SecurityGroupIds=[sg],
                                         TagSpecifications=[{"ResourceType": "vpc-endpoint", "Tags": _kv(tags)}]
                                         )["VpcEndpoint"]["VpcEndpointId"] for svc in ("ecr.api", "ecr.dkr", "logs")]
    out.update(vpc=vpc, subnets=subnets, security_group=sg, endpoints=endpoints)

    rds = c("rds")
    rds.create_db_subnet_group(DBSubnetGroupName=f"{prefix}-db", DBSubnetGroupDescription="db", SubnetIds=subnets, Tags=_kv(tags))
    rds.create_db_instance(DBInstanceIdentifier=f"{prefix}-legacy", DBInstanceClass=rds_class, Engine="postgres",
                           AllocatedStorage=20, MasterUsername="pdr_admin", ManageMasterUserPassword=True,
                           DBSubnetGroupName=f"{prefix}-db", Tags=_kv(tags), MultiAZ=False, PubliclyAccessible=False)
    out["db"] = f"{prefix}-legacy"

    s3 = c("s3")
    out["buckets"] = []
    for b in ("inputs", "lakehouse", "evidence"):
        name = f"{prefix}-{b}"
        kw = {} if region == "us-east-1" else {"CreateBucketConfiguration": {"LocationConstraint": region}}
        s3.create_bucket(Bucket=name, **kw)
        # pdr:bucket as the s3 module sets it (input, lakehouse, evidence)
        s3.put_bucket_tagging(Bucket=name, Tagging={"TagSet": _kv({**tags, "pdr:bucket": b.replace("inputs", "input")})})
        if b != "evidence":  # the evidence bucket starts empty, as in AWS: only the export writes it
            s3.put_object(Bucket=name, Key="placeholder.txt", Body=b"simulation")
        out["buckets"].append(name)

    logs = c("logs")
    out["log_groups"] = []
    for g in ("pipeline", "api", "states"):
        name = f"/pdr/{prefix}/{g}"
        logs.create_log_group(logGroupName=name, tags=tags)
        out["log_groups"].append(name)

    sm = c("secretsmanager")
    sm.create_secret(Name=f"{prefix}/legacy-dsn", SecretString="simulation-placeholder", Tags=_kv(tags))

    ecs = c("ecs")
    cluster = ecs.create_cluster(clusterName=prefix, tags=_kvl(tags))["cluster"]["clusterArn"]
    ecs.register_task_definition(family=f"{prefix}-pipeline", requiresCompatibilities=["FARGATE"], networkMode="awsvpc",
                                 cpu="2048", memory="8192", runtimePlatform={"cpuArchitecture": "ARM64",
                                                                             "operatingSystemFamily": "LINUX"},
                                 containerDefinitions=[{"name": "pipeline", "image": "registry.example/pipeline:sim", "cpu": 2048, "memory": 8192,
                                                        "essential": True}], tags=_kvl(tags))
    task_arns = []
    if tasks:
        r = ecs.run_task(cluster=cluster, taskDefinition=f"{prefix}-pipeline", count=tasks, launchType="FARGATE",
                         networkConfiguration={"awsvpcConfiguration": {"subnets": subnets, "securityGroups": [sg]}},
                         tags=_kvl(tags))
        task_arns = [t["taskArn"] for t in r["tasks"]]
    out.update(cluster=cluster, tasks=task_arns)

    iam = c("iam")
    role = iam.create_role(RoleName=f"{prefix}-states", AssumeRolePolicyDocument=json.dumps({
        "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "states.amazonaws.com"},
                                                "Action": "sts:AssumeRole"}]}))["Role"]["Arn"]
    sfn = c("stepfunctions")
    out["state_machines"] = [sfn.create_state_machine(
        name=f"{prefix}-{m}", roleArn=role, tags=_kvl(tags),
        definition=json.dumps({"StartAt": "Done", "States": {"Done": {"Type": "Succeed"}}}))["stateMachineArn"]
        for m in ("prepare", "legacy-cdc-refresh", "lakehouse-full-refresh", "smart-key-writer")]

    if with_alb:
        elb = c("elbv2")
        lb = elb.create_load_balancer(Name=f"{prefix}-api"[:32], Subnets=subnets, SecurityGroups=[sg], Scheme="internal",
                                      Type="application", Tags=_kv(tags))["LoadBalancers"][0]["LoadBalancerArn"]
        out["load_balancer"] = lb
    return out


def plant_foreign(session, region: str, other_deployment: str, expires_at: dt.datetime) -> dict:
    """Resources the controls must never select or list for the campaign: untagged, another
    project's, and another deployment of this project (expired, but not in the registry)."""
    assert_fake(session)
    c = lambda n: session.client(n, region_name=region)
    expired = expires_at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    other_project = {PROJECT_KEY: "someone-else", DEPLOYMENT_KEY: "d-foreign", EXPIRES_KEY: expired}
    other_dep = campaign_tags(other_deployment, expires_at, "pdr-sim-other")
    s3, ec2, rds, ecs = c("s3"), c("ec2"), c("rds"), c("ecs")
    kw = {} if region == "us-east-1" else {"CreateBucketConfiguration": {"LocationConstraint": region}}
    s3.create_bucket(Bucket="foreign-untagged-bucket", **kw)
    s3.create_bucket(Bucket="foreign-project-bucket", **kw)
    s3.put_bucket_tagging(Bucket="foreign-project-bucket", Tagging={"TagSet": _kv(other_project)})
    s3.create_bucket(Bucket="pdr-sim-other-inputs", **kw)
    s3.put_bucket_tagging(Bucket="pdr-sim-other-inputs", Tagging={"TagSet": _kv(other_dep)})
    vpc = ec2.create_vpc(CidrBlock="10.90.0.0/16")["Vpc"]["VpcId"]
    sub = ec2.create_subnet(VpcId=vpc, CidrBlock="10.90.1.0/24", AvailabilityZone=f"{region}a")["Subnet"]["SubnetId"]
    eip = ec2.allocate_address(Domain="vpc", TagSpecifications=[{"ResourceType": "elastic-ip", "Tags": _kv(other_project)}])
    nat = ec2.create_nat_gateway(SubnetId=sub, AllocationId=eip["AllocationId"],
                                 TagSpecifications=[{"ResourceType": "natgateway", "Tags": _kv(other_project)}])
    ec2.allocate_address(Domain="vpc")  # untagged EIP
    rds.create_db_instance(DBInstanceIdentifier="foreign-db", DBInstanceClass="db.t4g.micro", Engine="postgres",
                           AllocatedStorage=20, MasterUsername="x", MasterUserPassword="simulation-only-1",
                           Tags=_kv(other_project))
    rds.create_db_instance(DBInstanceIdentifier="pdr-sim-other-legacy", DBInstanceClass="db.t4g.micro", Engine="postgres",
                           AllocatedStorage=20, MasterUsername="x", MasterUserPassword="simulation-only-1",
                           Tags=_kv(other_dep))
    cl = ecs.create_cluster(clusterName="foreign-cluster")["cluster"]["clusterArn"]
    ecs.register_task_definition(family="foreign", requiresCompatibilities=["FARGATE"], networkMode="awsvpc", cpu="256",
                                 memory="512", containerDefinitions=[{"name": "x", "image": "x", "cpu": 256, "memory": 512, "essential": True}])
    ecs.run_task(cluster=cl, taskDefinition="foreign", count=1, launchType="FARGATE",
                 networkConfiguration={"awsvpcConfiguration": {"subnets": [sub]}})
    return {"nat_gateway": nat["NatGateway"]["NatGatewayId"], "vpc": vpc}


def lambda_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("handler.py", "def handler(event, context):\n    return {}\n")
    return buf.getvalue()
