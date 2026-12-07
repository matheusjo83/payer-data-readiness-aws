variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
}

variable "vpc_cidr" {
  description = "VPC CIDR block."
  type        = string
  default     = "10.42.0.0/16"
  validation {
    condition     = can(cidrnetmask(var.vpc_cidr)) && tonumber(split("/", var.vpc_cidr)[1]) <= 20
    error_message = "vpc_cidr must be a valid IPv4 CIDR of /20 or larger."
  }
}

variable "availability_zone_ids" {
  description = "Two us-east-1 zone IDs (IDs, not names, map identically in every account)."
  type        = list(string)
  default     = ["use1-az1", "use1-az2"]
  validation {
    condition     = length(var.availability_zone_ids) == 2 && alltrue([for z in var.availability_zone_ids : can(regex("^use1-az[0-9]$", z))])
    error_message = "availability_zone_ids must be exactly two us-east-1 zone IDs such as use1-az1."
  }
}

variable "enable_nat" {
  description = "Create a NAT gateway for the private subnets (monthly projections only; experiments run without NAT, D-13)."
  type        = bool
  default     = false
}
