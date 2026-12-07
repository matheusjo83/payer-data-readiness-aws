variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
}

variable "role_arn" {
  description = "Scheduler role allowed to start the campaign state machines (modules/iam-campaign)."
  type        = string
}

variable "schedules" {
  description = "Schedules by name: target state machine ARN and rate expression (ADR 0003: 30 and 5 minutes)."
  type = map(object({
    state_machine_arn = string
    expression        = string
  }))
  default = {}
  validation {
    condition     = alltrue([for s in values(var.schedules) : can(regex("^rate\\([1-9][0-9]* (minute|minutes|hour|hours)\\)$", s.expression))])
    error_message = "expressions must be rate(N minutes|hours); cron schedules are not used in campaigns."
  }
}

variable "enabled" {
  description = "Schedules run only inside a campaign window; disabled by default (ADR 0003)."
  type        = bool
  default     = false
}

variable "expires_at" {
  description = "RFC 3339 expiry of the deployment; schedules stop firing then even if teardown fails."
  type        = string
}
