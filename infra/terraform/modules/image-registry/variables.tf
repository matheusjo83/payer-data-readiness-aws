variable "images" {
  description = "Images kept in the persistent registry. C1 and C2 need only the pipeline image (A-81); api is added for C3, never k6 (its own gate, D-65)."
  type        = set(string)
  default     = ["pipeline"]
  validation {
    condition     = length(var.images) >= 1 && alltrue([for i in var.images : contains(["pipeline", "api"], i)])
    error_message = "images must be pipeline or api, the images built by images/build.sh (k6 stays outside: D-65)."
  }
}

variable "keep_releases" {
  description = "Release images (tags v*) kept per repository; older ones expire (A-81 retention)."
  type        = number
  default     = 2
  validation {
    condition     = var.keep_releases >= 1 && var.keep_releases <= 5
    error_message = "keep_releases must be between 1 and 5."
  }
}

variable "candidate_days" {
  description = "Days a non-release tagged image is kept."
  type        = number
  default     = 14
  validation {
    condition     = var.candidate_days >= 1 && var.candidate_days <= 30
    error_message = "candidate_days must be between 1 and 30."
  }
}
