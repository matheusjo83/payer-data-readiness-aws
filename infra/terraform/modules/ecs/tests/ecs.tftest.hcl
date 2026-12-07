# Offline only (ADR 0009). Placeholder image digest and ARNs.
mock_provider "aws" {}

variables {
  name_prefix        = "pdr-smoke-c1"
  execution_role_arn = "arn:aws:iam::111111111111:role/pdr/exec"
  task_role_arns = {
    "task-pipeline" = "arn:aws:iam::111111111111:role/pdr/pipeline"
    "task-api"      = "arn:aws:iam::111111111111:role/pdr/api"
  }
  log_group_names = { pipeline = "/pdr/pdr-smoke-c1/pipeline", api = "/pdr/pdr-smoke-c1/api" }
  families = {
    pipeline = { image = "registry.example/pipeline@sha256:0000000000000000000000000000000000000000000000000000000000000000", cpu = 4096, memory = 16384, ephemeral_gb = 60 }
    api      = { image = "registry.example/api@sha256:1111111111111111111111111111111111111111111111111111111111111111", cpu = 1024, memory = 4096, read_only_root = false }
  }
}

run "task_definitions" {
  command = plan

  assert {
    condition = alltrue([for t in aws_ecs_task_definition.this : alltrue([for c in jsondecode(t.container_definitions) :
    c.stopTimeout == 120 && c.privileged == false && c.logConfiguration.logDriver == "awslogs"])])
    error_message = "containers must stop within 120 s, be unprivileged and log to CloudWatch"
  }
  assert {
    condition     = jsondecode(aws_ecs_task_definition.this["pipeline"].container_definitions)[0].readonlyRootFilesystem == true
    error_message = "read-only root filesystem by default"
  }
  assert {
    condition     = aws_ecs_task_definition.this["pipeline"].ephemeral_storage[0].size_in_gib == 60
    error_message = "ephemeral storage from the family settings"
  }
  assert {
    condition     = aws_ecs_task_definition.this["api"].task_role_arn == "arn:aws:iam::111111111111:role/pdr/api"
    error_message = "each family runs with its own task role"
  }
  assert {
    condition     = aws_ecs_cluster_capacity_providers.this.capacity_providers == toset(["FARGATE"])
    error_message = "no Spot unless enabled"
  }
}

run "spot_only_when_enabled" {
  command = plan
  variables { enable_spot = true }

  assert {
    condition     = contains(aws_ecs_cluster_capacity_providers.this.capacity_providers, "FARGATE_SPOT") && one(aws_ecs_cluster_capacity_providers.this.default_capacity_provider_strategy).capacity_provider == "FARGATE"
    error_message = "Spot is registered but the default strategy stays on-demand"
  }
}

run "rejects_mutable_tag" {
  command = plan
  variables {
    families = { pipeline = { image = "registry.example/pipeline:latest", cpu = 1024, memory = 2048 } }
  }
  expect_failures = [var.families]
}

run "rejects_unpriced_size" {
  command = plan
  variables {
    families = { pipeline = { image = "registry.example/pipeline@sha256:0000000000000000000000000000000000000000000000000000000000000000", cpu = 16384, memory = 122880 } }
  }
  expect_failures = [var.families]
}
