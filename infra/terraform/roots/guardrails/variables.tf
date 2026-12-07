variable "account_id" {
  description = "Dedicated experiment account (D-10). Supplied at deploy time, never committed."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be 12 digits."
  }
}

variable "region" {
  description = "AWS region; only us-east-1 is authorized (D-05)."
  type        = string
  default     = "us-east-1"
  validation {
    condition     = var.region == "us-east-1"
    error_message = "Only us-east-1 is authorized (D-05)."
  }
}

variable "release" {
  description = "Release of this repository being deployed."
  type        = string
}

variable "upstream" {
  description = "Pinned upstream release (upstream.lock)."
  type        = string
}

variable "owner" {
  description = "Owner tag (a role or handle, not an email address)."
  type        = string
}
