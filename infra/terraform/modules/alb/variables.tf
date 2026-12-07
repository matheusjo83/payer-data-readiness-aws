variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
}

variable "enabled" {
  description = "Create the load balancer; only monthly API projection profiles (M2-M4) set it, never an experiment."
  type        = bool
  default     = false
}

variable "vpc_id" {
  description = "Campaign VPC (modules/network)."
  type        = string
}

variable "subnet_ids" {
  description = "Two private subnets in different zones (modules/network)."
  type        = list(string)
}

variable "tasks_security_group_id" {
  description = "Security group of the API tasks, which gets the only ingress rule from the load balancer."
  type        = string
}

variable "certificate_arn" {
  description = "ACM certificate for the HTTPS listener (required when enabled; supplied at deploy time)."
  type        = string
  default     = null
}

variable "target_port" {
  description = "Port of the API gateway container."
  type        = number
  default     = 8080
}

variable "allowed_cidrs" {
  description = "Client networks allowed to reach the listener; never the whole internet."
  type        = list(string)
  default     = []
  validation {
    condition     = alltrue([for c in var.allowed_cidrs : can(cidrnetmask(c)) && c != "0.0.0.0/0" && tonumber(split("/", c)[1]) >= 8])
    error_message = "allowed_cidrs must be valid IPv4 CIDRs no larger than /8; 0.0.0.0/0 is refused."
  }
}
