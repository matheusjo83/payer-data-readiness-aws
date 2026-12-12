variable "name_prefix" {
  description = "Prefix of resource names (modules/context); also the cluster name."
  type        = string
}

variable "region" {
  description = "Region, for the log configuration."
  type        = string
  default     = "us-east-1"
}

variable "families" {
  description = <<-EOT
    Task definitions by family (pipeline, api, utility, load). Only families listed here are
    registered; images arrive with the adapters in v0.3.0. Images must be pinned by digest.
  EOT
  type = map(object({
    image            = string
    cpu              = number
    memory           = number
    ephemeral_gb     = optional(number, 21)
    read_only_root   = optional(bool, true)
    cpu_architecture = optional(string, "X86_64")
  }))
  default = {}
  validation {
    condition = alltrue([for k in keys(var.families) : contains(concat(["pipeline", "api", "utility", "load"],
    [for f in keys(jsondecode(file("${path.module}/../../../smart-keys.json")).families) : f if f != "api"]), k)])
    error_message = "families must be among pipeline, api, utility, load and the key families of infra/smart-keys.json."
  }
  validation {
    condition     = alltrue([for f in values(var.families) : can(regex("^[^@\\s]+@sha256:[0-9a-f]{64}$", f.image))])
    error_message = "images must be pinned by digest (name@sha256:<64 hex>)."
  }
  validation {
    condition = alltrue([for f in values(var.families) : contains(
    ["512:1024", "1024:2048", "1024:4096", "2048:8192", "4096:16384"], "${f.cpu}:${f.memory}")])
    error_message = "cpu:memory must be one of 512:1024, 1024:2048, 1024:4096, 2048:8192, 4096:16384 (sizes priced in the cost model)."
  }
  validation {
    condition     = alltrue([for f in values(var.families) : f.ephemeral_gb >= 21 && f.ephemeral_gb <= 200])
    error_message = "ephemeral_gb must be between 21 and 200."
  }
  validation {
    condition     = alltrue([for f in values(var.families) : contains(["X86_64", "ARM64"], f.cpu_architecture)])
    error_message = "cpu_architecture must be X86_64 or ARM64."
  }
}

variable "execution_role_arn" {
  description = "Task execution role (modules/iam-campaign)."
  type        = string
}

variable "execution_role_arns" {
  description = "Execution role by family where it is not the shared one: each key family's own (modules/iam-campaign, A-58)."
  type        = map(string)
  default     = {}
}

variable "smart_secret_arns" {
  description = <<-EOT
    SMART client key secret ARNs by key name (modules/smart-keys, A-58). A key family's task gains
    an init container (pdr-keys) that alone receives the family's secrets and writes them read-only
    on task volumes; its main container starts after it succeeds and mounts them read-only.
  EOT
  type        = map(string)
  default     = {}
}

variable "task_role_arns" {
  description = "Task roles by family (modules/iam-campaign, keys task-<family>)."
  type        = map(string)
}

variable "log_group_names" {
  description = "Log group names by family (modules/observability)."
  type        = map(string)
}

variable "enable_spot" {
  description = "Register FARGATE_SPOT as a capacity provider (campaign C4); the default strategy stays on-demand."
  type        = bool
  default     = false
}

variable "test_profile" {
  description = <<-EOT
    Test profile (A-52, D-66): the api family gains the outage proxy container (loopback only, no
    port mapping, control socket on a task volume) that upstream's failure check switches to take
    the Provider Access FHIR server out of the gateway's reach without restarting it. Never in a
    default deployment; the default profile's api task has no proxy (tests/ecs.tftest.hcl).
  EOT
  type        = bool
  default     = false
}

variable "workload" {
  description = <<-EOT
    The workload settings of the families that run upstream steps (pdr-step): plain environment
    values (database hosts and names, the lakehouse data path, the dbt target) and secrets taken
    from Secrets Manager by the execution role (name => valueFrom, such as the RDS-managed master
    secret's "<arn>:username::"). Applied to the families in `families_with_workload` only; a
    secret value never appears in the task definition, only its reference.
  EOT
  type = object({
    environment = optional(map(string), {})
    secrets     = optional(map(string), {})
  })
  default = {}
  validation {
    condition     = length(setintersection(keys(var.workload.environment), keys(var.workload.secrets))) == 0
    error_message = "A workload name is either a plain value or a secret, never both."
  }
  validation {
    condition     = !contains(keys(var.workload.environment), "LAKEHOUSE_S3_ENDPOINT") && try(var.workload.environment["DBT_TARGET"], "s3") != "s3_emulator"
    error_message = "On AWS the lakehouse never uses the emulator endpoint (plain HTTP with credentials)."
  }
  validation {
    condition     = length([for k in keys(var.workload.environment) : k if startswith(upper(k), "AWS_ENDPOINT_URL")]) == 0
    error_message = "No custom AWS endpoint in a task: botocore would send signed requests to it."
  }
}

variable "families_with_workload" {
  description = "Families that receive the workload settings (the pipeline image's upstream steps)."
  type        = set(string)
  default     = ["pipeline"]
}
