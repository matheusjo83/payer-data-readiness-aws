variable "environment" {
  description = "Deployment profile: local, smoke, standard, benchmark or ha."
  type        = string
  validation {
    condition     = contains(["local", "smoke", "standard", "benchmark", "ha"], var.environment)
    error_message = "environment must be one of local, smoke, standard, benchmark, ha."
  }
}

variable "experiment_id" {
  description = "Experiment identifier, lowercase letters, digits and hyphens (for example c1-smoke)."
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{0,15}$", var.experiment_id))
    error_message = "experiment_id must be 1-16 characters of a-z, 0-9 and hyphens, starting with a letter or digit."
  }
}

variable "deployment_id" {
  description = "Unique identifier of one deployment, recorded in the lifecycle registry."
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{3,39}$", var.deployment_id))
    error_message = "deployment_id must be 4-40 characters of a-z, 0-9 and hyphens."
  }
}

variable "release" {
  description = "Release of this repository being deployed (for example v0.2.0)."
  type        = string
  validation {
    condition     = can(regex("^v[0-9]+\\.[0-9]+\\.[0-9]+$", var.release))
    error_message = "release must look like v0.2.0."
  }
}

variable "upstream" {
  description = "Pinned upstream release (upstream.lock)."
  type        = string
  validation {
    condition     = can(regex("^v[0-9]+\\.[0-9]+\\.[0-9]+$", var.upstream))
    error_message = "upstream must look like v3.5.0."
  }
}

variable "expires_at" {
  description = "RFC 3339 UTC time after which the watchdog may destroy the deployment."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$", var.expires_at)) && can(timecmp(var.expires_at, "2026-01-01T00:00:00Z"))
    error_message = "expires_at must be an RFC 3339 UTC time such as 2027-01-15T18:00:00Z."
  }
}

variable "owner" {
  description = "Owner tag (a role or handle, not an email address)."
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9._-]{1,64}$", var.owner))
    error_message = "owner must be 1-64 characters of letters, digits, dot, underscore or hyphen."
  }
}

variable "cost_center" {
  description = "Cost allocation tag."
  type        = string
  default     = "pdr-experiments"
}
