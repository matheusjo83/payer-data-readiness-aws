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
  description = "Run the watchdog schedule; false until its registry storage and read access are decided (before v0.8.0)."
  type        = bool
  default     = false
}
