variable "name_prefix" {
  description = "Prefix of resource names (modules/context)."
  type        = string
}

variable "images" {
  description = "One repository per image family (task definitions of item 0.2-08)."
  type        = set(string)
  default     = ["pipeline", "api", "utility", "load"]
  validation {
    condition     = alltrue([for i in var.images : can(regex("^[a-z][a-z0-9-]{1,30}$", i))])
    error_message = "image names must be lowercase letters, digits and hyphens."
  }
}

variable "keep_images" {
  description = "Tagged images kept per repository; older ones expire."
  type        = number
  default     = 5
  validation {
    condition     = var.keep_images >= 1 && var.keep_images <= 50
    error_message = "keep_images must be between 1 and 50."
  }
}

variable "force_delete" {
  description = "Allow destroy with images inside (true in experiment profiles)."
  type        = bool
  default     = true
}
