variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
}

variable "log_streams" {
  description = "Log groups to create under /pdr/<name_prefix>/: one per task family plus the state machines."
  type        = set(string)
  default     = ["pipeline", "api", "utility", "load", "states"]
}

variable "retention_days" {
  description = "Log retention; 1 day in experiments (evidence is exported to S3 before teardown)."
  type        = number
  default     = 1
  validation {
    condition     = contains([1, 3, 5, 7, 14, 30], var.retention_days)
    error_message = "retention_days must be one of 1, 3, 5, 7, 14, 30."
  }
}
