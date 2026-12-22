# Ephemeral campaign root (ADR 0007): everything created for one experiment and destroyed after it.

module "context" {
  source = "../../modules/context"

  environment   = var.environment
  experiment_id = var.experiment_id
  deployment_id = var.deployment_id
  release       = var.release
  upstream      = var.upstream
  expires_at    = var.expires_at
  owner         = var.owner
}

resource "terraform_data" "lifetime_guard" {
  lifecycle {
    precondition {
      condition = (timecmp(var.expires_at, plantimestamp()) > 0 &&
      timecmp(var.expires_at, timeadd(plantimestamp(), "${var.max_lifetime_hours}h")) <= 0)
      error_message = "expires_at must be in the future and at most max_lifetime_hours after the plan (D-05)."
    }
  }
}

module "network" {
  source = "../../modules/network"

  name_prefix = module.context.name_prefix
  enable_nat  = var.enable_nat
}

# Remove every rule from the VPC's default security group so nothing can use it by accident.
# A-70: no tags. CreateVpc creates this group untagged, so tagging it would be a post-creation
# ec2:CreateTags, which the deploy role may not make (G2: EC2 tags only at creation). With the
# provider alias without default_tags, AWS provider 6.75.0 calls CreateTags only when the
# desired tags differ from the group's (none), and still revokes every rule at creation.
# Terraform's delete is a no-op; AWS deletes the group with the VPC. The cleanup and the
# inventory never select it (no ownership tags), as intended.
resource "aws_default_security_group" "locked" {
  provider = aws.untagged

  vpc_id  = module.network.vpc_id
  ingress = []
  egress  = []
}

module "security_groups" {
  source = "../../modules/security-groups"

  name_prefix = module.context.name_prefix
  vpc_id      = module.network.vpc_id
}

module "s3" {
  source = "../../modules/s3"

  name_prefix = module.context.name_prefix
}

# A-81: with the persistent registry (the guardrails root's output image_repository_arns, passed at
# deploy time), the campaign creates no repository of its own and its task execution role pulls
# from pdr-images only. Without it (offline tests, earlier profiles) the per-campaign repositories
# of modules/ecr remain.
module "ecr" {
  source = "../../modules/ecr"
  count  = length(var.image_repository_arns) == 0 ? 1 : 0

  name_prefix = module.context.name_prefix
}

locals {
  repository_arns = length(var.image_repository_arns) > 0 ? var.image_repository_arns : module.ecr[0].repository_arns
}

# The SMART client keys (A-58, D-68): one secret per key, no value from Terraform; the families
# that act as SMART clients run the pipeline image at the pipeline's size (the steps moved out of
# the pipeline family, not added: the same task-seconds).
locals {
  smart               = jsondecode(file("${path.module}/../../../smart-keys.json"))
  smart_step_families = sort([for f, d in local.smart.families : f if f != "api"])
  smart_families = contains(keys(var.task_sizes), "pipeline") && contains(keys(var.task_images), "pipeline") ? {
    for f in local.smart_step_families : f => merge(var.task_sizes["pipeline"], { image = var.task_images["pipeline"] })
  } : {}
}

module "smart_keys" {
  source = "../../modules/smart-keys"

  name_prefix = module.context.name_prefix
}

module "iam" {
  source = "../../modules/iam-campaign"

  name_prefix              = module.context.name_prefix
  account_id               = var.account_id
  region                   = var.region
  bucket_arns              = module.s3.bucket_arns
  repository_arns          = local.repository_arns
  db_secret_arns           = module.rds.secret_arns
  smart_secret_arns        = module.smart_keys.secret_arns
  permissions_boundary_arn = "arn:aws:iam::${var.account_id}:policy/pdr/pdr-boundary" # created by the guardrails root
}

module "rds" {
  source = "../../modules/rds"

  name_prefix           = module.context.name_prefix
  subnet_ids            = module.network.private_subnet_ids
  security_group_id     = module.security_groups.db_security_group_id
  multi_az              = var.db_multi_az
  ephemeral             = var.db_ephemeral
  backup_retention_days = var.db_backup_retention_days
  instances = {
    legacy  = { instance_class = var.db_instance_class, storage_gb = var.db_storage_gb }
    catalog = { instance_class = var.db_instance_class, storage_gb = var.db_storage_gb }
  }
}

module "observability" {
  source = "../../modules/observability"

  name_prefix = module.context.name_prefix
  log_streams = toset(concat(["pipeline", "api", "utility", "load", "states"], local.smart_step_families))
}

module "ecs" {
  source = "../../modules/ecs"

  name_prefix = module.context.name_prefix
  region      = var.region
  families = merge({ for k, s in var.task_sizes : k => merge(s, { image = var.task_images[k] }) if contains(keys(var.task_images), k) },
  local.smart_families)
  execution_role_arn  = module.iam.role_arns["execution"]
  execution_role_arns = { for f, a in module.iam.execution_role_arns : f => a if a != module.iam.role_arns["execution"] }
  smart_secret_arns   = module.smart_keys.secret_arns
  task_role_arns      = module.iam.role_arns
  log_group_names     = module.observability.log_group_names
  enable_spot         = var.enable_spot
  # The SMART key writer runs an upstream step too (fhir-clients reads the lakehouse); it uses the
  # shared execution role, which already reads the database secrets (no IAM change).
  families_with_workload = ["pipeline", "smart-clients"]
  # The upstream steps' settings on AWS (docs/06, environment.py builds the DSNs from the parts;
  # TLS is required, sslmode=require: no CA bundle in the image yet, backlog 0.8-23).
  workload = {
    environment = {
      PDR_DEPLOYMENT_ID = var.deployment_id
      # B2 (D-89): what one task generates for another (data/pbm, data/synthea), per deployment,
      # with a SHA-256 manifest; destroyed with the lakehouse bucket (force_destroy).
      PDR_ARTIFACTS = "s3://${module.s3.bucket_names["lakehouse"]}/prepared/${var.deployment_id}/"
      # 0.8-24: the external files (Synthea, code systems) the deploy job puts in this deployment's
      # input bucket (tools/inputs/campaign.py); pdr-step checks each SHA-256 and never downloads.
      PDR_INPUTS                = "s3://${module.s3.bucket_names["input"]}/staged/${var.deployment_id}/"
      DBT_TARGET                = "s3"
      LAKEHOUSE_DATA_PATH       = "s3://${module.s3.bucket_names["lakehouse"]}/lakehouse"
      LEGACY_PG_HOST            = module.rds.endpoints["legacy"]
      LEGACY_PG_DBNAME          = module.rds.database_names["legacy"]
      LEGACY_PG_SSLMODE         = "require"
      LAKEHOUSE_CATALOG_HOST    = module.rds.endpoints["catalog"]
      LAKEHOUSE_CATALOG_DBNAME  = module.rds.database_names["catalog"]
      LAKEHOUSE_CATALOG_SSLMODE = "require"
    }
    secrets = {
      LEGACY_PG_USER             = "${module.rds.secret_arns_by_name["legacy"]}:username::"
      LEGACY_PG_PASSWORD         = "${module.rds.secret_arns_by_name["legacy"]}:password::"
      LAKEHOUSE_CATALOG_USER     = "${module.rds.secret_arns_by_name["catalog"]}:username::"
      LAKEHOUSE_CATALOG_PASSWORD = "${module.rds.secret_arns_by_name["catalog"]}:password::"
    }
  }
}

module "step_functions" {
  source = "../../modules/step-functions"

  name_prefix   = module.context.name_prefix
  role_arn      = module.iam.role_arns["states"]
  log_group_arn = module.observability.log_group_arns["states"]
  definitions = {
    for name in var.state_machines : name => templatefile("${path.module}/../../../state-machines/${name}.asl.json", {
      cluster                  = module.ecs.cluster_arn
      pipeline_task_definition = try(module.ecs.task_definition_arns["pipeline"], "")
      # The SMART writer family (A-58, A-79), run by smart-key-writer.
      smart_clients_task_definition = try(module.ecs.task_definition_arns["smart-clients"], "")
      task_subnet_id                = module.network.public_subnet_id
      tasks_security_group_id       = module.security_groups.tasks_security_group_id
      slot_check_function           = "${module.context.name_prefix}-slot-check"
    })
  }
}

module "scheduler" {
  source = "../../modules/scheduler"

  name_prefix = module.context.name_prefix
  role_arn    = module.iam.role_arns["scheduler"]
  enabled     = var.schedules_enabled
  expires_at  = var.expires_at
  schedules = {
    for k, s in var.schedules : k => {
      state_machine_arn = module.step_functions.state_machine_arns[s.state_machine]
      expression        = s.expression
    }
  }
}

module "alb" {
  source = "../../modules/alb"

  name_prefix             = module.context.name_prefix
  enabled                 = var.enable_alb
  vpc_id                  = module.network.vpc_id
  subnet_ids              = module.network.private_subnet_ids
  tasks_security_group_id = module.security_groups.tasks_security_group_id
  certificate_arn         = var.alb_certificate_arn
  allowed_cidrs           = var.alb_allowed_cidrs
}
