# Offline only (ADR 0009).
mock_provider "aws" {}

variables {
  name_prefix = "pdr-smoke-c1"
  vpc_id      = "vpc-0123456789abcdef0"
}

run "no_inbound_from_the_internet" {
  command = plan

  assert {
    condition     = alltrue([for r in aws_vpc_security_group_ingress_rule.db_from_clients : r.cidr_ipv4 == null && r.cidr_ipv6 == null])
    error_message = "no ingress rule may use a CIDR (only security group references)"
  }
  assert {
    condition     = alltrue([for r in aws_vpc_security_group_ingress_rule.db_from_clients : r.from_port == 5432 && r.to_port == 5432])
    error_message = "database ingress must be PostgreSQL only"
  }
  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.db_from_clients) == 2
    error_message = "the database accepts exactly the task and lambda groups"
  }
  assert {
    condition     = alltrue([for r in aws_vpc_security_group_egress_rule.https : r.from_port == 443 && r.to_port == 443 && r.ip_protocol == "tcp"])
    error_message = "internet egress must be HTTPS only"
  }
  assert {
    condition     = alltrue([for r in aws_vpc_security_group_egress_rule.postgres : r.cidr_ipv4 == null])
    error_message = "PostgreSQL egress must target the database group, not a CIDR"
  }
}
