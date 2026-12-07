# Observability (item 0.2-09): one log group per task family and for the state machines, with a
# short retention (logs are exported to the evidence bucket before teardown, ADR 0008), and the
# campaign alert topic. CloudWatch alarms are not created here: the budget alerts live in the
# guardrails root (0.2-12) and workload alarms come with the lifecycle controls of v0.4.0.

resource "aws_cloudwatch_log_group" "this" {
  for_each          = var.log_streams
  name              = "/pdr/${var.name_prefix}/${each.key}"
  retention_in_days = var.retention_days

  # checkov:skip=CKV_AWS_158: AWS managed encryption by decision D-14; customer managed keys only in production-like projections
  # checkov:skip=CKV_AWS_338: retention shorter than one year by design (ephemeral experiments, logs exported as evidence)
}

resource "aws_sns_topic" "alerts" {
  name              = "${var.name_prefix}-alerts"
  kms_master_key_id = "alias/aws/sns"
}
