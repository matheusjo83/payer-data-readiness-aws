variable "account_id" {
  description = "Dedicated experiment account (D-10)."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be 12 digits."
  }
}

variable "region" {
  description = "The only region where campaign resources may exist (D-05)."
  type        = string
  default     = "us-east-1"
}

variable "github_repository" {
  description = "owner/name of the repository whose workflows may assume the deploy role."
  type        = string
  default     = "matheusjo83/payer-data-readiness-aws"
  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must be owner/name."
  }
}

variable "github_environment" {
  description = "Protected GitHub environment (required reviewers) the deploy job runs in."
  type        = string
  default     = "aws-campaign"
  validation {
    condition     = can(regex("^[A-Za-z0-9._-]+$", var.github_environment))
    error_message = "github_environment must be a plain environment name, no wildcards."
  }
}
