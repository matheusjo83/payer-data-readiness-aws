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

variable "environment" {
  description = "Deployment profile (see modules/context)."
  type        = string
}

variable "experiment_id" {
  description = "Experiment identifier (see modules/context)."
  type        = string
}

variable "deployment_id" {
  description = "Deployment identifier recorded in the lifecycle registry."
  type        = string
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

variable "expires_at" {
  description = "RFC 3339 UTC expiry, at most 24 hours after the plan (D-05)."
  type        = string
}

variable "max_lifetime_hours" {
  description = "Maximum infrastructure lifetime (D-05)."
  type        = number
  default     = 24
  validation {
    condition     = var.max_lifetime_hours > 0 && var.max_lifetime_hours <= 24
    error_message = "max_lifetime_hours must be in (0, 24] (D-05)."
  }
}

variable "enable_nat" {
  description = "NAT gateway for private subnets; false in every experiment profile (D-13)."
  type        = bool
  default     = false
}

variable "db_instance_class" {
  description = "Class of both databases (allowlist in modules/rds; db.m7g.large for the benchmark, D-11)."
  type        = string
  default     = "db.t4g.small"
}

variable "db_storage_gb" {
  description = "gp3 storage of each database."
  type        = number
  default     = 20
}

variable "db_multi_az" {
  description = "Multi-AZ databases (ha profile only)."
  type        = bool
  default     = false
}

variable "task_sizes" {
  description = "Task sizes by family, set by the deployment profile (cost-relevant; see modules/ecs)."
  type = map(object({
    cpu              = number
    memory           = number
    ephemeral_gb     = optional(number, 21)
    read_only_root   = optional(bool, true)
    cpu_architecture = optional(string, "X86_64")
  }))
  default = {}
}

variable "task_images" {
  description = "Digest-pinned images by family, supplied at deploy time (v0.3.0 builds them). A task definition is registered only for families with both a size and an image."
  type        = map(string)
  default     = {}
}

variable "db_ephemeral" {
  description = "Experiment databases: no final snapshot, no deletion protection (false only for the ha projection profile)."
  type        = bool
  default     = true
}

variable "db_backup_retention_days" {
  description = "Automated backup retention of the databases (0 in experiments)."
  type        = number
  default     = 0
}

variable "enable_spot" {
  description = "Register FARGATE_SPOT (campaign C4)."
  type        = bool
  default     = false
}

variable "state_machines" {
  description = <<-EOT
    State machines to deploy, by definition name in infra/state-machines/ (ADR 0003); the
    environment values (cluster, task definition, subnet, security group) are filled in here.
    cdc-slot-monitor waits for its Lambda, whose database connection is open decision A-27.
  EOT
  type        = set(string)
  default     = ["prepare", "legacy-cdc-refresh", "lakehouse-full-refresh", "smart-key-writer", "scale-benchmark"]
  validation {
    condition     = alltrue([for n in var.state_machines : contains(["prepare", "legacy-cdc-refresh", "lakehouse-full-refresh", "smart-key-writer", "scale-benchmark"], n)])
    error_message = "state_machines: one of prepare, legacy-cdc-refresh, lakehouse-full-refresh, smart-key-writer, scale-benchmark (cdc-slot-monitor after decision A-27)."
  }
}

variable "schedules" {
  description = "Schedules by name: the state machine (a key of state_machines) and a rate expression."
  type = map(object({
    state_machine = string
    expression    = string
  }))
  default = {}
}

variable "schedules_enabled" {
  description = "Enable the schedules for this campaign window (disabled by default, ADR 0003)."
  type        = bool
  default     = false
}

variable "enable_alb" {
  description = "Internal ALB for the monthly API projections; false in every experiment profile."
  type        = bool
  default     = false
}

variable "alb_certificate_arn" {
  description = "ACM certificate for the ALB (deploy-time input, never committed)."
  type        = string
  default     = null
}

variable "alb_allowed_cidrs" {
  description = "Client networks allowed to reach the internal ALB."
  type        = list(string)
  default     = []
}

variable "image_repository_arns" {
  description = "A-81: the persistent registry's repositories by image (guardrails root output image_repository_arns), supplied at deploy time; empty keeps the per-campaign repositories."
  type        = map(string)
  default     = {}
  validation {
    # Checked field by field: partition, service, region, a 12-digit account, pdr-images/<image>.
    condition = alltrue([for k, a in var.image_repository_arns : length(split(":", a)) == 6 &&
      startswith(a, "arn:aws:ecr:us-east-1:") && can(regex("^[0-9]{12}$", split(":", a)[4])) &&
    split(":", a)[5] == "repository/pdr-images/${k}"])
    error_message = "image_repository_arns must name pdr-images/<image> repositories in us-east-1, keyed by image."
  }
}

variable "require_persistent_images" {
  description = "A-81: refuse a plan whose task images are not pulled by digest from the persistent registry (the C1 campaign workflow sets it)."
  type        = bool
  default     = false
}

