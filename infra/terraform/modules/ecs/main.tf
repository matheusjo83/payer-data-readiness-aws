# ECS (item 0.2-08): one cluster per campaign and one Fargate task definition per family. Tasks
# are started by Step Functions (0.2-10), not by long-running services. Every container stops
# within 120 seconds of SIGTERM (the Fargate maximum), logs to its family's log group, runs with
# a read-only root filesystem unless the family opts out, and writes scratch data to /scratch on
# task ephemeral storage. No container has any Linux capability (D-125): every image runs as an
# ordinary user, and none of its programs needs one, so a program that could gain some finds none.

resource "aws_ecs_cluster" "this" {
  name = var.name_prefix

  setting {
    name  = "containerInsights"
    value = "disabled"
  }

  # checkov:skip=CKV_AWS_65: Container Insights off in experiments (per-metric cost); the benchmark records its own metrics
}

resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name       = aws_ecs_cluster.this.name
  capacity_providers = var.enable_spot ? ["FARGATE", "FARGATE_SPOT"] : ["FARGATE"]

  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 1
  }
}

resource "aws_ecs_task_definition" "this" {
  for_each = var.families

  family                   = "${var.name_prefix}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = tostring(each.value.cpu)
  memory                   = tostring(each.value.memory)
  execution_role_arn       = lookup(var.execution_role_arns, each.key, var.execution_role_arn)
  task_role_arn            = var.task_role_arns["task-${each.key}"]

  lifecycle {
    precondition {
      condition = (!contains(keys(local.smart.families), each.key) || (each.key == "api" && !local.smart_enabled) || (local.smart_enabled
      && contains(keys(var.execution_role_arns), each.key) == (try(local.smart.families[each.key].access, "") == "read")))
      error_message = "a key family needs smart_secret_arns and, if it reads keys, its own execution role (A-58)."
    }
  }

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = each.value.cpu_architecture
  }

  ephemeral_storage {
    size_in_gib = each.value.ephemeral_gb
  }

  volume {
    name = "scratch"
  }

  dynamic "volume" {
    for_each = [for d in lookup(local.key_dirs, each.key, []) : "smart-${d}"]
    content {
      name = volume.value
    }
  }

  dynamic "volume" {
    for_each = var.test_profile && each.key == "api" ? ["outage-control"] : []
    content {
      name = volume.value
    }
  }

  container_definitions = jsonencode(concat([{
    name                   = each.key
    image                  = each.value.image
    essential              = true
    stopTimeout            = 120
    readonlyRootFilesystem = each.value.read_only_root
    privileged             = false
    linuxParameters        = local.no_capabilities
    mountPoints = concat([{ sourceVolume = "scratch", containerPath = "/scratch", readOnly = false }],
    [for d in lookup(local.key_dirs, each.key, []) : { sourceVolume = "smart-${d}", containerPath = "${local.smart.families[each.key].root}/${d}", readOnly = true }])
    environment = concat([{ name = "TMPDIR", value = "/scratch" }], lookup(local.smart_environment, each.key, []),
    contains(var.families_with_workload, each.key) ? [for k in sort(keys(var.workload.environment)) : { name = k, value = var.workload.environment[k] }] : [])
    secrets   = contains(var.families_with_workload, each.key) ? [for k in sort(keys(var.workload.secrets)) : { name = k, valueFrom = var.workload.secrets[k] }] : []
    dependsOn = contains(keys(local.key_init), each.key) ? [{ containerName = "pdr-keys", condition = "SUCCESS" }] : []
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = var.log_group_names[each.key]
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = each.key
      }
    }
    }], contains(keys(local.key_init), each.key) ? [local.key_init[each.key]] : [],
  var.test_profile && each.key == "api" ? [local.outage_proxy[each.key]] : []))
}

locals {
  no_capabilities = { capabilities = { drop = ["ALL"], add = [] } }

  # A-58 (D-68): the SMART client keys, from infra/smart-keys.json. Only the families registered
  # here and only when the key secrets exist.
  smart         = jsondecode(file("${path.module}/../../../smart-keys.json"))
  smart_enabled = length(var.smart_secret_arns) > 0
  key_readers   = [for f in keys(var.families) : f if local.smart_enabled && contains(keys(local.smart.families), f) && try(local.smart.families[f].access, "") == "read"]
  key_path      = { for k, s in local.smart.secrets : k => try(s.file, s.bundle) }
  key_dirs      = { for f in local.key_readers : f => sort(distinct([for k in local.smart.families[f].secrets : split("/", local.key_path[k])[0]])) }
  key_env       = { for k in keys(local.smart.secrets) : k => "PDR_KEY_${upper(replace(k, "-", "_"))}" }
  # The init program in each image: the API image's copy, or the adapters in the pipeline image.
  key_init_program = { for f in local.key_readers : f => f == "api" ? "/opt/pdr/key_init.py" : "/opt/adapters/pdr_adapters/key_init.py" }

  smart_environment = { for f in keys(var.families) : f => concat(
    contains(keys(local.smart.families), f) && f != "api" && local.smart_enabled ? [{ name = "PDR_SMART_KEYS", value = "volume" }] : [],
    try(local.smart.families[f].access, "") == "write" && local.smart_enabled ? [{ name = "PDR_SMART_SECRETS", value = jsonencode(var.smart_secret_arns) }] : [],
  ) }

  # The init container: receives its family's secrets (and nothing else does), checks every key,
  # writes them 0400 on the key volumes and exits; the main container depends on its success.
  key_init = { for f in local.key_readers : f => {
    name                   = "pdr-keys"
    image                  = var.families[f].image
    essential              = false
    stopTimeout            = 120
    user                   = "10001"
    readonlyRootFilesystem = true
    privileged             = false
    linuxParameters        = local.no_capabilities
    entryPoint             = ["python", "-I", local.key_init_program[f]]
    command = flatten(concat(["--root", local.smart.families[f].root], [for k in local.smart.families[f].secrets :
      can(local.smart.secrets[k].file) ? ["--file", "${local.key_env[k]}=${local.smart.secrets[k].file}"] :
    ["--bundle", "${local.key_env[k]}=${local.smart.secrets[k].bundle}", "--pattern", local.smart.secrets[k].pattern]]))
    secrets      = [for k in local.smart.families[f].secrets : { name = local.key_env[k], valueFrom = var.smart_secret_arns[k] }]
    portMappings = []
    environment  = []
    mountPoints  = [for d in local.key_dirs[f] : { sourceVolume = "smart-${d}", containerPath = "${local.smart.families[f].root}/${d}", readOnly = false }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = var.log_group_names[f]
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = "pdr-keys"
      }
    }
  } }
}

locals {
  # The outage proxy of the test profile (A-52, D-66): the API image's /opt/pdr/outage_proxy.py,
  # listening on loopback in front of the Provider Access HAPI server; switched over a Unix socket
  # on a task volume, by the proxy's own user only. Not essential: its exit never stops the task.
  outage_proxy = { for k, f in var.families : k => {
    name                   = "fhir-outage-proxy"
    image                  = f.image
    essential              = false
    stopTimeout            = 120
    user                   = "10001"
    readonlyRootFilesystem = true
    privileged             = false
    linuxParameters        = local.no_capabilities
    command = ["python", "-I", "/opt/pdr/outage_proxy.py", "--listen", "127.0.0.1:8099",
    "--upstream", "127.0.0.1:8080", "--control", "/run/pdr-outage/control.sock"]
    portMappings = []
    mountPoints  = [{ sourceVolume = "outage-control", containerPath = "/run/pdr-outage", readOnly = false }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = var.log_group_names[k]
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = "fhir-outage-proxy"
      }
    }
  } if k == "api" }
}
