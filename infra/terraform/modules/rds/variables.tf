variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
}

variable "subnet_ids" {
  description = "Private subnets in two zones (modules/network)."
  type        = list(string)
  validation {
    condition     = length(var.subnet_ids) == 2
    error_message = "exactly two private subnets are expected."
  }
}

variable "security_group_id" {
  description = "Database security group (modules/security-groups)."
  type        = string
}

variable "instances" {
  description = <<-EOT
    The two upstream databases: "legacy" (the CDC source, logical replication on) and "catalog"
    (the DuckLake catalog). Classes are limited to those priced in cost/cost-model.json.
  EOT
  type = map(object({
    instance_class = string
    storage_gb     = number
  }))
  default = {
    legacy  = { instance_class = "db.t4g.small", storage_gb = 20 }
    catalog = { instance_class = "db.t4g.small", storage_gb = 20 }
  }
  validation {
    condition     = toset(keys(var.instances)) == toset(["legacy", "catalog"])
    error_message = "instances must be exactly legacy and catalog."
  }
  validation {
    condition     = alltrue([for i in values(var.instances) : contains(["db.t4g.small", "db.t4g.medium", "db.m7g.large"], i.instance_class)])
    error_message = "instance_class must be one of db.t4g.small, db.t4g.medium, db.m7g.large (priced in the cost model; D-11)."
  }
  validation {
    condition     = alltrue([for i in values(var.instances) : i.storage_gb >= 20 && i.storage_gb <= 100])
    error_message = "storage_gb must be between 20 and 100."
  }
}

variable "engine_version" {
  description = "PostgreSQL major version, as upstream v3.5.0 (minor versions follow AWS defaults)."
  type        = string
  default     = "16"
  validation {
    condition     = var.engine_version == "16"
    error_message = "Only PostgreSQL 16 is supported (upstream v3.5.0)."
  }
}

variable "multi_az" {
  description = "Multi-AZ deployment; only the ha profile (projection M4) sets it."
  type        = bool
  default     = false
}

variable "backup_retention_days" {
  description = "Automated backup retention; 0 or 1 in experiments."
  type        = number
  default     = 0
  validation {
    condition     = var.backup_retention_days >= 0 && var.backup_retention_days <= 7
    error_message = "backup_retention_days must be between 0 and 7."
  }
}

variable "ephemeral" {
  description = "Experiment mode: no final snapshot, automated backups deleted, no deletion protection."
  type        = bool
  default     = true
}
