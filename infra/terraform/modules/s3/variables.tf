variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
  validation {
    condition     = length(var.name_prefix) <= 31
    error_message = "name_prefix must be at most 31 characters so that bucket prefixes fit in 37."
  }
}

variable "force_destroy" {
  description = "Allow destroy to empty the buckets (true in experiment profiles: nothing is kept after the evidence export)."
  type        = bool
  default     = true
}

variable "expiration_days" {
  description = "Objects expire after this many days, a backstop to the teardown (ADR 0008)."
  type        = number
  default     = 7
  validation {
    condition     = var.expiration_days >= 1 && var.expiration_days <= 90
    error_message = "expiration_days must be between 1 and 90."
  }
}
