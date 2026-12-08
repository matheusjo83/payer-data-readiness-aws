# ECS (item 0.2-08): one cluster per campaign and one Fargate task definition per family. Tasks
# are started by Step Functions (0.2-10), not by long-running services. Every container stops
# within 120 seconds of SIGTERM (the Fargate maximum), logs to its family's log group, runs with
# a read-only root filesystem unless the family opts out, and writes scratch data to /scratch on
# task ephemeral storage.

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
  execution_role_arn       = var.execution_role_arn
  task_role_arn            = var.task_role_arns["task-${each.key}"]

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
    mountPoints            = [{ sourceVolume = "scratch", containerPath = "/scratch", readOnly = false }]
    environment            = [{ name = "TMPDIR", value = "/scratch" }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = var.log_group_names[each.key]
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = each.key
      }
    }
  }], var.test_profile && each.key == "api" ? [local.outage_proxy[each.key]] : []))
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
