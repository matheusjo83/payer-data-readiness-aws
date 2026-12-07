variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
}

variable "role_arn" {
  description = "Step Functions role (modules/iam-campaign)."
  type        = string
}

variable "log_group_arn" {
  description = "ARN of the states log group (modules/observability)."
  type        = string
}

variable "definitions" {
  description = <<-EOT
    State machine definitions (Amazon States Language JSON) by name, for example
    legacy-cdc-refresh, lakehouse-full-refresh, cdc-slot-monitor (ADR 0003). Built in v0.3.0;
    every definition is also checked by tools/checks/check_repo.py when committed.
  EOT
  type        = map(string)
  default     = {}
  validation {
    condition     = alltrue([for k in keys(var.definitions) : can(regex("^[a-z][a-z0-9-]{2,40}$", k))])
    error_message = "state machine names must be lowercase letters, digits and hyphens."
  }
  validation {
    condition     = alltrue([for d in values(var.definitions) : can(jsondecode(d).StartAt) && can(jsondecode(d).States)])
    error_message = "every definition must be States Language JSON with StartAt and States."
  }
  validation {
    condition     = alltrue([for d in values(var.definitions) : try(jsondecode(d).TimeoutSeconds > 0 && jsondecode(d).TimeoutSeconds <= 86400, false)])
    error_message = "every definition needs a global TimeoutSeconds between 1 and 86400 (ADR 0003, D-05)."
  }
  validation {
    condition = alltrue([for d in values(var.definitions) : alltrue([for s in values(jsondecode(d).States) :
    s.Type != "Task" || can(s.TimeoutSeconds) || can(s.TimeoutSecondsPath)])])
    error_message = "every Task state needs TimeoutSeconds (ADR 0003); nested states are checked by check_repo.py."
  }
}
