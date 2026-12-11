variable "account_id" {
  description = "Dedicated experiment account (D-10)."
  type        = string
}

variable "watchdog_role_arn" {
  description = "Execution role of the watchdog (modules/iam-guardrails)."
  type        = string
}

variable "monthly_limit_usd" {
  description = "Monthly budget: the campaign cap (D-05)."
  type        = number
  default     = 50
  validation {
    condition     = var.monthly_limit_usd > 0 && var.monthly_limit_usd <= 50
    error_message = "the budget may not exceed the USD 50 campaign cap (D-05)."
  }
}

variable "alert_thresholds_usd" {
  description = "Actual-spend alert thresholds (D-05)."
  type        = list(number)
  default     = [5, 10, 20, 35]
}

variable "watchdog_enabled" {
  description = "Run the watchdog schedule; enable after the deployment registry is initialized."
  type        = bool
  default     = false
}

# D-75: a new account's Lambda quota of 10 concurrent executions cannot reserve any, because AWS
# keeps at least 10 unreserved. Without a reservation, one watchdog at a time still holds in
# practice: one hourly schedule, a 120-second timeout, and an invoke denied to every GitHub role
# and bounded campaign role. Set 1 once the account quota is raised.
variable "watchdog_reserved_concurrency" {
  description = "Reserved concurrent executions for the watchdog; null (no reservation) or 1."
  type        = number
  default     = null
  validation {
    condition     = var.watchdog_reserved_concurrency == null ? true : var.watchdog_reserved_concurrency == 1
    error_message = "watchdog_reserved_concurrency must be null or 1 (one watchdog at a time)."
  }
}
