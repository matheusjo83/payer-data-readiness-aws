# Offline only (ADR 0009).
mock_provider "aws" {
  override_during = plan
  override_data {
    target = data.aws_region.current
    values = { region = "us-east-1" }
  }
}

variables {
  name_prefix = "pdr-smoke-c1"
}

run "experiment_network_has_no_nat" {
  command = plan

  assert {
    condition     = length(aws_nat_gateway.this) == 0 && length(aws_eip.nat) == 0 && length(aws_route.private_nat) == 0
    error_message = "NAT must be absent unless enable_nat is true (D-13)"
  }
  assert {
    condition     = aws_subnet.public.map_public_ip_on_launch == false
    error_message = "public subnet must not assign public IPs by default"
  }
  assert {
    condition     = length(aws_default_security_group.this.ingress) == 0 && length(aws_default_security_group.this.egress) == 0
    error_message = "default security group must have no rules"
  }
  assert {
    condition     = aws_vpc_endpoint.s3.vpc_endpoint_type == "Gateway" && aws_vpc_endpoint.s3.service_name == "com.amazonaws.us-east-1.s3"
    error_message = "S3 must use a gateway endpoint"
  }
  assert {
    condition     = toset([for s in aws_subnet.private : s.availability_zone_id]) == toset(["use1-az1", "use1-az2"])
    error_message = "private subnets must span the two zones"
  }
  assert {
    condition     = length(setintersection(toset([aws_subnet.public.cidr_block]), toset(aws_subnet.private[*].cidr_block))) == 0
    error_message = "subnet CIDRs must not overlap"
  }
}

run "nat_only_when_asked" {
  command = plan
  variables { enable_nat = true }

  assert {
    condition     = length(aws_nat_gateway.this) == 1 && aws_route.private_nat[0].destination_cidr_block == "0.0.0.0/0"
    error_message = "enable_nat must create one NAT gateway and the private default route"
  }
}

run "rejects_other_region_zones" {
  command = plan
  variables { availability_zone_ids = ["euw1-az1", "euw1-az2"] }
  expect_failures = [var.availability_zone_ids]
}

run "rejects_small_vpc" {
  command = plan
  variables { vpc_cidr = "10.0.0.0/24" }
  expect_failures = [var.vpc_cidr]
}
