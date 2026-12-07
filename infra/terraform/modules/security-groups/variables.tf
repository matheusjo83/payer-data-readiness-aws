variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
}

variable "vpc_id" {
  description = "VPC of the campaign (modules/network)."
  type        = string
}
