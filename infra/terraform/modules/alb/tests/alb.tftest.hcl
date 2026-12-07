# Offline only (ADR 0009).
mock_provider "aws" {}

variables {
  name_prefix             = "pdr-ha-m4"
  vpc_id                  = "vpc-x"
  subnet_ids              = ["subnet-a", "subnet-b"]
  tasks_security_group_id = "sg-tasks"
}

run "absent_by_default" {
  command = plan

  assert {
    condition     = length(aws_lb.this) == 0 && length(aws_security_group.alb) == 0 && length(aws_vpc_security_group_ingress_rule.tasks_from_alb) == 0
    error_message = "no load balancer and no task ingress unless enabled"
  }
}

run "internal_https_only" {
  command = plan
  variables {
    enabled         = true
    certificate_arn = "arn:aws:acm:us-east-1:111111111111:certificate/x"
    allowed_cidrs   = ["10.100.0.0/16"]
  }

  assert {
    condition     = aws_lb.this[0].internal && aws_lb.this[0].drop_invalid_header_fields
    error_message = "internal, dropping invalid headers"
  }
  assert {
    condition     = aws_lb_listener.https[0].protocol == "HTTPS" && aws_lb_listener.https[0].ssl_policy == "ELBSecurityPolicy-TLS13-1-2-2021-06"
    error_message = "HTTPS with the TLS 1.3/1.2 policy"
  }
  assert {
    condition     = alltrue([for r in aws_vpc_security_group_ingress_rule.https : r.cidr_ipv4 != "0.0.0.0/0" && r.from_port == 443])
    error_message = "HTTPS from allowed networks only"
  }
}

run "rejects_whole_internet" {
  command = plan
  variables { allowed_cidrs = ["0.0.0.0/0"] }
  expect_failures = [var.allowed_cidrs]
}

run "requires_certificate" {
  command = plan
  variables {
    enabled       = true
    allowed_cidrs = ["10.100.0.0/16"]
  }
  expect_failures = [aws_lb.this]
}
