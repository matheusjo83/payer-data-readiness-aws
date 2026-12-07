variable "name_prefix" {
  description = "Prefix of resource names (modules/context); also the ECS cluster name."
  type        = string
}

variable "account_id" {
  description = "Account of the campaign, used to build ARNs and confused-deputy conditions."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be 12 digits."
  }
}

variable "region" {
  description = "Region of the campaign."
  type        = string
  default     = "us-east-1"
}

variable "bucket_arns" {
  description = "Bucket ARNs by purpose: input, lakehouse, evidence (modules/s3)."
  type        = map(string)
  validation {
    condition     = toset(keys(var.bucket_arns)) == toset(["input", "lakehouse", "evidence"])
    error_message = "bucket_arns must have exactly input, lakehouse and evidence."
  }
}

variable "repository_arns" {
  description = "ECR repository ARNs by image family (modules/ecr)."
  type        = map(string)
}

variable "db_secret_arns" {
  description = "Secrets Manager ARNs of the RDS-managed master secrets (modules/rds); empty until it exists."
  type        = list(string)
  default     = []
}

variable "permissions_boundary_arn" {
  description = "Permissions boundary attached to every role (from the guardrails root); null only in tests."
  type        = string
  default     = null
}
