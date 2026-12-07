# Optional internal Application Load Balancer (item 0.2-11) for the monthly API projections only.
# Internal by design: the network has one public subnet and an internet-facing ALB needs two zones;
# clients reach it from explicitly allowed networks (VPN, peering), never from 0.0.0.0/0.
# HTTPS only with a TLS 1.3/1.2 policy; invalid headers dropped.

resource "aws_security_group" "alb" {
  count       = var.enabled ? 1 : 0
  name        = "${var.name_prefix}-alb"
  description = "Internal ALB: HTTPS from allowed networks, forward to API tasks"
  vpc_id      = var.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "https" {
  for_each          = var.enabled ? toset(var.allowed_cidrs) : toset([])
  security_group_id = aws_security_group.alb[0].id
  description       = "HTTPS from an allowed client network"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = each.value
}

resource "aws_vpc_security_group_egress_rule" "to_tasks" {
  count                        = var.enabled ? 1 : 0
  security_group_id            = aws_security_group.alb[0].id
  description                  = "Forward to the API tasks"
  ip_protocol                  = "tcp"
  from_port                    = var.target_port
  to_port                      = var.target_port
  referenced_security_group_id = var.tasks_security_group_id
}

resource "aws_vpc_security_group_ingress_rule" "tasks_from_alb" {
  count                        = var.enabled ? 1 : 0
  security_group_id            = var.tasks_security_group_id
  description                  = "API traffic from the internal load balancer only"
  ip_protocol                  = "tcp"
  from_port                    = var.target_port
  to_port                      = var.target_port
  referenced_security_group_id = aws_security_group.alb[0].id
}

resource "aws_lb" "this" {
  count                      = var.enabled ? 1 : 0
  name                       = substr("${var.name_prefix}-alb", 0, 32)
  internal                   = true
  load_balancer_type         = "application"
  subnets                    = var.subnet_ids
  security_groups            = [aws_security_group.alb[0].id]
  drop_invalid_header_fields = true
  enable_deletion_protection = false

  lifecycle {
    precondition {
      condition     = var.certificate_arn != null
      error_message = "certificate_arn is required when the load balancer is enabled."
    }
  }

  # checkov:skip=CKV_AWS_91: access logs off (projection profile; storage cost); enable before any real traffic
  # checkov:skip=CKV2_AWS_28: no WAF on an internal load balancer reachable only from allowed networks
  # checkov:skip=CKV_AWS_150: deletion protection off: destroyable like every campaign resource
}

resource "aws_lb_target_group" "api" {
  count       = var.enabled ? 1 : 0
  name        = substr("${var.name_prefix}-api", 0, 32)
  port        = var.target_port
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    path    = "/health"
    matcher = "200"
  }
}

resource "aws_lb_listener" "https" {
  count             = var.enabled ? 1 : 0
  load_balancer_arn = aws_lb.this[0].arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api[0].arn
  }
}
