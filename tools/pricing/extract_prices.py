#!/usr/bin/env python3
"""Extract the unit prices the cost model uses from the AWS Price List bulk files.

Source: the public AWS Price List Bulk API (no credentials, no account access):

    https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<offer>/current/us-east-1/index.json

Usage:

    python tools/pricing/extract_prices.py download --dir <cache dir>   # fetch the offer files
    python tools/pricing/extract_prices.py extract  --dir <cache dir> --out cost/prices.us-east-1.json

`extract` writes one entry per priced item: the SKU, the usage type, the unit, the
public On-Demand list price in USD, the offer file's publication date and the
SHA-256 of the offer file it came from, so every price can be traced and checked
again. An item whose filter matches no SKU, or more than one distinct price,
fails the extraction instead of being guessed.

Prices are public list prices before free tier, credits, discounts and taxes.
Fargate Spot and EC2 Spot prices are not in the Price List (they vary); the cost
model uses On-Demand as their upper bound.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{offer}/current/us-east-1/index.json"
LOCATION = "US East (N. Virginia)"

OFFERS = [
    "AmazonECS", "AmazonRDS", "AmazonS3", "AWSLambda", "AmazonStates", "AmazonCloudWatch",
    "AWSSecretsManager", "awskms", "AmazonVPC", "AmazonECR", "AWSELB", "AmazonAthena",
    "AWSGlue", "AmazonSNS", "AWSQueueService", "AWSEvents", "AmazonEC2", "AWSDataTransfer",
]


def eq(**attrs):
    """Filter: every attribute equals the given value."""
    return lambda a: all(a.get(k) == v for k, v in attrs.items())


# item id -> (offer, attribute filter, price dimension filter on its description or None)
ITEMS: dict[str, tuple] = {
    # Compute: ECS on Fargate (Linux)
    "fargate.x86.vcpu_hour": ("AmazonECS", eq(usagetype="USE1-Fargate-vCPU-Hours:perCPU"), None),
    "fargate.x86.gb_hour": ("AmazonECS", eq(usagetype="USE1-Fargate-GB-Hours"), None),
    "fargate.arm.vcpu_hour": ("AmazonECS", eq(usagetype="USE1-Fargate-ARM-vCPU-Hours:perCPU"), None),
    "fargate.arm.gb_hour": ("AmazonECS", eq(usagetype="USE1-Fargate-ARM-GB-Hours"), None),
    "fargate.ephemeral_storage.gb_hour": ("AmazonECS", eq(usagetype="USE1-Fargate-EphemeralStorage-GB-Hours"), None),

    # Compute: EC2 (Linux, shared tenancy, no pre-installed software)
    **{
        f"ec2.{itype}.hour": ("AmazonEC2", eq(location=LOCATION, instanceType=itype, operatingSystem="Linux",
                                               tenancy="Shared", preInstalledSw="NA", capacitystatus="Used",
                                               licenseModel="No License required"), None)
        for itype in ("m7g.xlarge", "m7i.xlarge", "m7g.2xlarge", "r7g.xlarge", "r7i.xlarge",
                      "c7g.xlarge", "t4g.small", "t4g.medium")
    },
    "ebs.gp3.gb_month": ("AmazonEC2", eq(location=LOCATION, usagetype="EBS:VolumeUsage.gp3"), None),
    "ebs.snapshot.gb_month": ("AmazonEC2", eq(location=LOCATION, usagetype="EBS:SnapshotUsage"), None),

    # Database: RDS for PostgreSQL
    **{
        f"rds.pg.{itype}.{dep.lower()}.hour": ("AmazonRDS", eq(location=LOCATION, databaseEngine="PostgreSQL",
                                                                instanceType=itype, deploymentOption=dep),
                                               lambda d: "instance hour" in d and "unused" not in d)
        for itype in ("db.t4g.micro", "db.t4g.small", "db.t4g.medium", "db.t4g.large", "db.m7g.large",
                      "db.r7g.large")
        for dep in ("Single-AZ", "Multi-AZ")
    },
    "rds.pg.gp3.single_az.gb_month": ("AmazonRDS", eq(location=LOCATION, usagetype="RDS:GP3-Storage",
                                                       databaseEngine="PostgreSQL"), None),
    "rds.pg.gp3.multi_az.gb_month": ("AmazonRDS", eq(location=LOCATION, usagetype="RDS:Multi-AZ-GP3-Storage",
                                                      databaseEngine="PostgreSQL"), None),
    "rds.pg.t4g.cpu_credit.vcpu_hour": ("AmazonRDS", eq(location=LOCATION, usagetype="CPUCredits:db.t4g",
                                                         databaseEngine="PostgreSQL"), None),
    "rds.backup.gb_month": ("AmazonRDS", eq(location=LOCATION, usagetype="RDS:ChargedBackupUsage",
                                            databaseEngine="PostgreSQL"), None),

    # Storage: S3 Standard
    "s3.standard.gb_month_first_50tb": ("AmazonS3", eq(location=LOCATION, usagetype="TimedStorage-ByteHrs"),
                                        "first50"),
    "s3.request.put_copy_post_list": ("AmazonS3", eq(location=LOCATION, usagetype="Requests-Tier1"), None),
    "s3.request.get_and_other": ("AmazonS3", eq(location=LOCATION, usagetype="Requests-Tier2"), None),

    # Containers: ECR
    "ecr.storage.gb_month": ("AmazonECR", eq(location=LOCATION, usagetype="TimedStorage-ByteHrs"), None),

    # Serverless: Lambda, Step Functions, EventBridge, SQS, SNS
    "lambda.x86.gb_second": ("AWSLambda", eq(location=LOCATION, usagetype="Lambda-GB-Second"), "tier1"),
    "lambda.arm.gb_second": ("AWSLambda", eq(location=LOCATION, usagetype="Lambda-GB-Second-ARM"), "tier1"),
    "lambda.requests": ("AWSLambda", eq(location=LOCATION, usagetype="Request"), None),
    "sfn.standard.state_transition": ("AmazonStates", eq(location=LOCATION, usagetype="USE1-StateTransition"), None),
    "eventbridge.scheduler.invocation": ("AWSEvents", eq(location=LOCATION, usagetype="USE1-ScheduledInvocation"), "paid"),
    "sqs.standard.request": ("AWSQueueService", eq(location=LOCATION, usagetype="Requests-RBP"), "tier1"),
    "sns.request": ("AmazonSNS", eq(location=LOCATION, usagetype="Requests-Tier1"), "paid"),

    # Observability: CloudWatch
    "cloudwatch.logs.ingest.gb": ("AmazonCloudWatch", eq(location=LOCATION, usagetype="USE1-DataProcessing-Bytes"),
                                  "paid"),
    "cloudwatch.logs.storage.gb_month": ("AmazonCloudWatch", eq(location=LOCATION, usagetype="USE1-TimedStorage-ByteHrs"),
                                         "paid"),
    "cloudwatch.metric.month": ("AmazonCloudWatch", eq(location=LOCATION, usagetype="CW:MetricMonitorUsage"),
                                "first10k"),
    "cloudwatch.alarm.standard.month": ("AmazonCloudWatch", eq(location=LOCATION, usagetype="CW:AlarmMonitorUsage"),
                                        None),

    # Security: Secrets Manager, KMS
    "secretsmanager.secret.month": ("AWSSecretsManager", eq(location=LOCATION, usagetype="USE1-AWSSecretsManager-Secrets"), None),
    "secretsmanager.api.request": ("AWSSecretsManager", eq(location=LOCATION, usagetype="USE1-AWSSecretsManagerAPIRequest"), None),
    "kms.key.month": ("awskms", eq(location=LOCATION, usagetype="us-east-1-KMS-Keys"), None),
    "kms.request": ("awskms", eq(location=LOCATION, usagetype="us-east-1-KMS-Requests"), "paid"),

    # Network: NAT gateway, VPC endpoints, public IPv4, ALB
    "vpc.nat_gateway.hour": ("AmazonEC2", eq(location=LOCATION, usagetype="NatGateway-Hours"), None),
    "vpc.nat_gateway.gb": ("AmazonEC2", eq(location=LOCATION, usagetype="NatGateway-Bytes"), None),
    "vpc.interface_endpoint.hour": ("AmazonVPC", eq(location=LOCATION, usagetype="USE1-VpcEndpoint-Hours"), None),
    "vpc.interface_endpoint.gb": ("AmazonVPC", eq(location=LOCATION, usagetype="USE1-VpcEndpoint-Bytes"), "first"),
    "vpc.public_ipv4.in_use.hour": ("AmazonVPC", eq(location=LOCATION, usagetype="USE1-PublicIPv4:InUseAddress"), None),
    "elb.alb.hour": ("AWSELB", eq(location=LOCATION, usagetype="LoadBalancerUsage", operation="LoadBalancing:Application"), None),
    "elb.alb.lcu_hour": ("AWSELB", eq(location=LOCATION, usagetype="LCUUsage", operation="LoadBalancing:Application"), None),

    "transfer.internet_out.gb_first_10tb": ("AWSDataTransfer", eq(fromLocation=LOCATION, toLocation="External",
                                                                 usagetype="DataTransfer-Out-Bytes"), "first"),
    "transfer.inter_az.gb_each_direction": ("AWSDataTransfer", eq(fromLocation=LOCATION, toLocation=LOCATION,
                                                                  usagetype="DataTransfer-Regional-Bytes"), None),

    # Analytics: Athena, Glue Data Catalog
    "athena.tb_scanned": ("AmazonAthena", eq(location=LOCATION, usagetype="USE1-DataScannedInTB"), None),
    "glue.catalog.request": ("AWSGlue", eq(location=LOCATION, usagetype="USE1-Catalog-Request"), "paid"),
    "glue.catalog.object_month": ("AWSGlue", eq(location=LOCATION, usagetype="USE1-Catalog-Storage"), "paid"),
}

# Price dimension selectors for tiered prices.
TIER = {
    "first50": lambda pd: pd.get("beginRange") == "0" and pd.get("endRange") == "51200",
    "first10k": lambda pd: pd.get("beginRange") == "0",
    "tier1": lambda pd: pd.get("beginRange") == "0",
    "first": lambda pd: pd.get("beginRange") == "0",
    "paid": lambda pd: float(pd["pricePerUnit"].get("USD", "0")) > 0,
}


def download(cache: Path) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    for offer in OFFERS:
        url = BASE.format(offer=offer)
        print(f"GET {url}", file=sys.stderr)
        with urllib.request.urlopen(url, timeout=600) as r, open(cache / f"{offer}.json", "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def extract(cache: Path, out: Path) -> int:
    offers: dict[str, dict] = {}
    meta: dict[str, dict] = {}
    for offer in sorted({v[0] for v in ITEMS.values()}):
        path = cache / f"{offer}.json"
        offers[offer] = json.loads(path.read_text())
        meta[offer] = {"publicationDate": offers[offer].get("publicationDate"), "sha256": sha256(path),
                       "url": BASE.format(offer=offer)}
    result, problems = {}, []
    for item, (offer, pred, dim) in ITEMS.items():
        data = offers[offer]
        found = []
        for sku, product in data["products"].items():
            if not pred(product.get("attributes", {})):
                continue
            for term in data["terms"].get("OnDemand", {}).get(sku, {}).values():
                for pd in term["priceDimensions"].values():
                    if dim is None:
                        ok = True
                    elif callable(dim):
                        ok = dim(pd["description"])
                    else:
                        ok = TIER[dim](pd)
                    if ok:
                        found.append({"sku": sku, "usagetype": product["attributes"].get("usagetype"),
                                      "description": pd["description"], "unit": pd["unit"],
                                      "usd": float(pd["pricePerUnit"]["USD"]),
                                      "effectiveDate": term.get("effectiveDate")})
        prices = {f["usd"] for f in found}
        if len(prices) != 1:
            problems.append(f"{item}: {len(found)} price dimensions, {len(prices)} distinct prices "
                            f"{sorted(prices)[:6]}")
            continue
        entry = found[0]
        entry["offer"] = offer
        entry["matching_skus"] = sorted({f["sku"] for f in found})
        result[item] = entry
    for p in problems:
        print("UNRESOLVED", p, file=sys.stderr)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"region": "us-east-1", "location": LOCATION, "currency": "USD",
                               "price_type": "public On-Demand list price, before free tier, credits, "
                                             "discounts and taxes",
                               "offers": meta, "prices": result}, indent=2, sort_keys=True) + "\n")
    print(f"{len(result)} of {len(ITEMS)} items resolved -> {out}", file=sys.stderr)
    return 1 if problems else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["download", "extract"])
    ap.add_argument("--dir", type=Path, required=True, help="directory of the offer files")
    ap.add_argument("--out", type=Path, default=Path("cost/prices.us-east-1.json"))
    args = ap.parse_args()
    if args.command == "download":
        download(args.dir)
        return 0
    return extract(args.dir, args.out)


if __name__ == "__main__":
    sys.exit(main())
