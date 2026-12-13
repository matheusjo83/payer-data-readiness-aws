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

# The GitHub OIDC provider already exists in the experiment account (created by hand, 2026-12-10,
# docs/17-oidc-iam-roles.md section 8). An account holds one provider per URL, so the first apply of
# this root must adopt it instead of creating it. Set to true only for that apply, after the owner
# approves the plan; it imports, it does not create, change or delete the provider.
variable "import_existing_oidc_provider" {
  description = "Import the existing GitHub OIDC provider into this root's state on the next plan/apply."
  type        = bool
  default     = false
}

variable "service_linked_roles" {
  description = "AWS services whose service-linked role the campaigns need (ADR 0014): created here, never by a GitHub role."
  type        = list(string)
  default     = ["ecs.amazonaws.com", "rds.amazonaws.com"]
  validation {
    condition     = alltrue([for s in var.service_linked_roles : contains(["ecs.amazonaws.com", "rds.amazonaws.com", "elasticloadbalancing.amazonaws.com"], s)])
    error_message = "only the services the campaign root uses (ECS, RDS; ELB for the ALB profiles)."
  }
}
