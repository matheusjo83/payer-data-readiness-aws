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
  description = "owner/name of the repository whose workflows may assume the GitHub roles."
  type        = string
  default     = "matheusjo83/payer-data-readiness-aws"
  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must be owner/name."
  }
}

# GitHub issues OIDC subjects in the immutable format (owner and repository IDs) for repositories
# created after 2026-07-15; this repository's OIDC settings report use_immutable_subject = true
# (docs/17-oidc-iam-roles.md section 2). The IDs are public GitHub identifiers, not AWS data.
variable "github_immutable_subject" {
  description = "Trust the immutable subject format repo:OWNER@OWNER-ID/REPO@REPO-ID:... (D-73 proposed)."
  type        = bool
  default     = true
}

variable "github_owner_id" {
  description = "Numeric GitHub ID of the repository owner (immutable subject format)."
  type        = string
  default     = "139911423"
  validation {
    condition     = can(regex("^[0-9]{1,20}$", var.github_owner_id))
    error_message = "github_owner_id must be a numeric GitHub ID."
  }
}

variable "github_repository_id" {
  description = "Numeric GitHub ID of the repository (immutable subject format)."
  type        = string
  default     = "1487703066"
  validation {
    condition     = can(regex("^[0-9]{1,20}$", var.github_repository_id))
    error_message = "github_repository_id must be a numeric GitHub ID."
  }
}

variable "github_environments" {
  description = "Protected GitHub environment of each responsibility (D-73 proposed). Each GitHub role trusts only its own environments."
  type = object({
    deploy  = string
    cleanup = string
    run     = string
    audit   = string
    publish = string
  })
  default = {
    deploy  = "aws-campaign"
    cleanup = "aws-campaign-cleanup"
    run     = "aws-campaign-run"
    audit   = "aws-audit"
    publish = "aws-publish"
  }
  validation {
    condition     = alltrue([for e in values(var.github_environments) : can(regex("^[A-Za-z0-9._-]+$", e))])
    error_message = "github_environments must be plain environment names, no wildcards."
  }
  validation {
    condition     = length(distinct(values(var.github_environments))) == length(values(var.github_environments))
    error_message = "each responsibility needs its own environment; a shared environment would share the trust boundary."
  }
}

variable "github_workflows" {
  description = "Workflow file, on the default branch, that each GitHub role trusts through job_workflow_ref."
  type = object({
    campaign  = string
    cleanup   = string
    reconcile = string
    publish   = string
  })
  default = {
    campaign  = "campaign.yml"
    cleanup   = "cleanup.yml"
    reconcile = "reconcile.yml"
    publish   = "publish.yml"
  }
  validation {
    condition     = alltrue([for w in values(var.github_workflows) : can(regex("^[A-Za-z0-9._-]+\\.ya?ml$", w))])
    error_message = "github_workflows must be plain workflow file names."
  }
}

variable "github_branch" {
  description = "The only branch whose workflow definitions the GitHub roles trust (job_workflow_ref)."
  type        = string
  default     = "main"
  validation {
    condition     = can(regex("^[A-Za-z0-9._/-]+$", var.github_branch)) && !strcontains(var.github_branch, "*")
    error_message = "github_branch must be a plain branch name."
  }
}

variable "bind_workflow" {
  description = "Also require token.actions.githubusercontent.com:job_workflow_ref to name the trusted workflow on the trusted branch. Fails closed if IAM does not evaluate the key."
  type        = bool
  default     = true
}

variable "protected_vpc_ids" {
  description = "IDs of the account's default VPCs in the region, denied to every GitHub role (D1, D-76). Read at plan time by the guardrails root; never committed."
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for id in var.protected_vpc_ids : can(regex("^vpc-[0-9a-f]{8,17}$", id))])
    error_message = "protected_vpc_ids must be VPC IDs (vpc-...)."
  }
}
