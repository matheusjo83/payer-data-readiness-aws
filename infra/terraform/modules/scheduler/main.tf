# EventBridge Scheduler (item 0.2-10, ADR 0003): schedules are DISABLED unless the campaign
# enables them, and every schedule ends at the deployment's expiry, so a failed teardown cannot
# leave pipelines running beyond the 24-hour window (D-05).

resource "aws_scheduler_schedule" "this" {
  for_each = var.schedules

  name                = "${var.name_prefix}-${each.key}"
  schedule_expression = each.value.expression
  state               = var.enabled ? "ENABLED" : "DISABLED"
  end_date            = var.expires_at

  # checkov:skip=CKV_AWS_297: AWS owned key by decision D-14; customer managed keys only in production-like projections

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = each.value.state_machine_arn
    role_arn = var.role_arn

    retry_policy {
      maximum_retry_attempts       = 0 # the next tick is the retry; state machines retry their own steps
      maximum_event_age_in_seconds = 300
    }
  }
}
