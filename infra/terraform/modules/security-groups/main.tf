# Security groups (item 0.2-03). No group accepts traffic from the internet:
# - tasks: no inbound; outbound HTTPS (AWS APIs, ECR, S3, upstream inputs) and PostgreSQL to the
#   database group only;
# - lambda: the same outbound rules, for functions that reach the database (watchdog, utilities);
# - database: PostgreSQL inbound from the task and lambda groups only; no outbound rule.
# Rules are separate resources so every one of them is visible to the tests.

resource "aws_security_group" "tasks" {
  name        = "${var.name_prefix}-tasks"
  description = "ECS tasks: no inbound, HTTPS and PostgreSQL outbound"
  vpc_id      = var.vpc_id
  tags        = { Name = "${var.name_prefix}-tasks" }
  # checkov:skip=CKV2_AWS_5: attached by the ECS task definitions, 0.2-08, through a module output, which Checkov does not follow across module boundaries
}

resource "aws_security_group" "lambda" {
  name        = "${var.name_prefix}-lambda"
  description = "Lambda functions: no inbound, HTTPS and PostgreSQL outbound"
  vpc_id      = var.vpc_id
  tags        = { Name = "${var.name_prefix}-lambda" }
  # checkov:skip=CKV2_AWS_5: attached by the Lambda functions, 0.2-12, through a module output, which Checkov does not follow across module boundaries
}

resource "aws_security_group" "db" {
  name        = "${var.name_prefix}-db"
  description = "RDS PostgreSQL: inbound 5432 from tasks and lambda only"
  vpc_id      = var.vpc_id
  tags        = { Name = "${var.name_prefix}-db" }
  # checkov:skip=CKV2_AWS_5: attached by the RDS instances, 0.2-07, through a module output, which Checkov does not follow across module boundaries
}

locals {
  clients = {
    tasks  = aws_security_group.tasks.id
    lambda = aws_security_group.lambda.id
  }
}

resource "aws_vpc_security_group_egress_rule" "https" {
  for_each          = local.clients
  security_group_id = each.value
  description       = "HTTPS to AWS service endpoints and public inputs"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "postgres" {
  for_each                     = local.clients
  security_group_id            = each.value
  description                  = "PostgreSQL to the database group"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.db.id
}

resource "aws_vpc_security_group_ingress_rule" "db_from_clients" {
  for_each                     = local.clients
  security_group_id            = aws_security_group.db.id
  description                  = "PostgreSQL from ${each.key}"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = each.value
}
