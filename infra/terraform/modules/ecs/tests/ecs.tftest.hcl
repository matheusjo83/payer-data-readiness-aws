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
    condition = alltrue([for t in aws_ecs_task_definition.this : alltrue([for c in jsondecode(t.container_definitions) :
    c.linuxParameters.capabilities.drop == ["ALL"] && length(c.linuxParameters.capabilities.add) == 0])])
    error_message = "no container keeps a Linux capability (D-125)"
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

run "default_profile_has_no_outage_proxy" {
  command = plan

  assert {
    condition = alltrue([for t in aws_ecs_task_definition.this : alltrue([for c in jsondecode(t.container_definitions) :
    c.name != "fhir-outage-proxy"])])
    error_message = "the outage proxy exists only in the test profile (A-52, D-66)"
  }
  assert {
    condition     = length(jsondecode(aws_ecs_task_definition.this["api"].container_definitions)) == 1
    error_message = "the default api task has one container"
  }
  assert {
    condition     = alltrue([for t in aws_ecs_task_definition.this : alltrue([for v in t.volume : v.name != "outage-control"])])
    error_message = "no outage control volume in the default profile"
  }
}

run "test_profile_adds_the_proxy_to_api_only" {
  command = plan
  variables { test_profile = true }

  assert {
    condition = alltrue([for t in aws_ecs_task_definition.this : alltrue([for c in jsondecode(t.container_definitions) :
    c.linuxParameters.capabilities.drop == ["ALL"]])])
    error_message = "the added container keeps no Linux capability either (D-125)"
  }
  assert {
    condition     = length(jsondecode(aws_ecs_task_definition.this["pipeline"].container_definitions)) == 1
    error_message = "only the api family gets the proxy"
  }
  assert {
    condition = alltrue([for c in jsondecode(aws_ecs_task_definition.this["api"].container_definitions) :
      c.essential == false && length(c.portMappings) == 0 && c.user == "10001" && c.readonlyRootFilesystem == true &&
      c.command[4] == "127.0.0.1:8099" && c.mountPoints[0].sourceVolume == "outage-control"
    if c.name == "fhir-outage-proxy"])
    error_message = "the proxy: not essential, no port mapping, loopback only, non-root, read-only root, control on its volume"
  }
  assert {
    condition     = length([for c in jsondecode(aws_ecs_task_definition.this["api"].container_definitions) : c if c.name == "fhir-outage-proxy"]) == 1
    error_message = "the test profile's api task has the proxy"
  }
  assert {
    condition     = contains([for v in aws_ecs_task_definition.this["api"].volume : v.name], "outage-control")
    error_message = "the control socket's volume on the api task"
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

# A-58 (D-68): the SMART client keys reach a task through its init container only.
run "key_families_init_container" {
  command = plan
  variables {
    test_profile = true
    task_role_arns = {
      "task-api"            = "arn:aws:iam::111111111111:role/pdr/api"
      "task-smart-security" = "arn:aws:iam::111111111111:role/pdr/security"
      "task-smart-clients"  = "arn:aws:iam::111111111111:role/pdr/clients"
      "task-pipeline"       = "arn:aws:iam::111111111111:role/pdr/pipeline"
    }
    execution_role_arns = {
      api              = "arn:aws:iam::111111111111:role/pdr/exec-api"
      "smart-security" = "arn:aws:iam::111111111111:role/pdr/exec-smart-security"
    }
    smart_secret_arns = {
      for k in keys(jsondecode(file("../../../smart-keys.json")).secrets) :
      k => "arn:aws:secretsmanager:us-east-1:111111111111:secret:pdr-smoke-c1/smart/${k}-AbCdEf"
    }
    log_group_names = { pipeline = "/p", api = "/a", "smart-security" = "/s", "smart-clients" = "/c" }
    families = {
      pipeline         = { image = "registry.example/pipeline@sha256:0000000000000000000000000000000000000000000000000000000000000000", cpu = 4096, memory = 16384 }
      api              = { image = "registry.example/api@sha256:1111111111111111111111111111111111111111111111111111111111111111", cpu = 1024, memory = 4096 }
      "smart-security" = { image = "registry.example/pipeline@sha256:0000000000000000000000000000000000000000000000000000000000000000", cpu = 1024, memory = 4096 }
      "smart-clients"  = { image = "registry.example/pipeline@sha256:0000000000000000000000000000000000000000000000000000000000000000", cpu = 1024, memory = 4096 }
    }
  }

  # Only the init container receives secrets, and exactly its family's.
  assert {
    condition = alltrue([for t in aws_ecs_task_definition.this : alltrue([for c in jsondecode(t.container_definitions) :
    c.linuxParameters.capabilities.drop == ["ALL"]])])
    error_message = "the added container keeps no Linux capability either (D-125)"
  }
  assert {
    condition = alltrue([for f, t in aws_ecs_task_definition.this : alltrue([for c in jsondecode(t.container_definitions) :
    length(try(c.secrets, [])) == 0 || c.name == "pdr-keys"])])
    error_message = "a container other than the init container receives secrets"
  }
  assert {
    condition = toset([for x in one([for c in jsondecode(aws_ecs_task_definition.this["smart-security"].container_definitions) : c if c.name == "pdr-keys"]).secrets : x.valueFrom]) == toset([
    for k in jsondecode(file("../../../smart-keys.json")).families["smart-security"].secrets : var.smart_secret_arns[k]])
    error_message = "the init container must receive exactly its family's secrets"
  }
  assert {
    condition     = toset([for x in one([for c in jsondecode(aws_ecs_task_definition.this["api"].container_definitions) : c if c.name == "pdr-keys"]).secrets : x.name]) == toset(["PDR_KEY_GATEWAY_PATIENT_ACCESS", "PDR_KEY_GATEWAY_PROVIDER_ACCESS"])
    error_message = "the API task receives the two gateway keys only"
  }
  # The main container starts after the init container succeeds and mounts the keys read-only.
  assert {
    condition = alltrue([for f in ["api", "smart-security"] : jsondecode(aws_ecs_task_definition.this[f].container_definitions)[0].dependsOn == [
    { containerName = "pdr-keys", condition = "SUCCESS" }]])
    error_message = "the main container must wait for the init container's success"
  }
  assert {
    condition = alltrue([for f in ["api", "smart-security"] : alltrue([for m in jsondecode(aws_ecs_task_definition.this[f].container_definitions)[0].mountPoints :
    m.readOnly if startswith(m.sourceVolume, "smart-")])])
    error_message = "the main container mounts the keys read-only"
  }
  assert {
    condition = alltrue([for m in one([for c in jsondecode(aws_ecs_task_definition.this["smart-security"].container_definitions) : c if c.name == "pdr-keys"]).mountPoints :
    contains(["/opt/upstream/data/fhir_auth/keys", "/opt/upstream/data/fhir_auth/gateway"], m.containerPath)])
    error_message = "the keys are written where upstream reads them"
  }
  assert {
    condition = alltrue([for c in jsondecode(aws_ecs_task_definition.this["api"].container_definitions) :
    !anytrue([for m in c.mountPoints : startswith(m.sourceVolume, "smart-")]) if c.name != "api" && c.name != "pdr-keys"])
    error_message = "only the containers that need the keys mount them (not the outage proxy)"
  }
  assert {
    condition = alltrue([for f in ["api", "smart-security"] : one([for c in jsondecode(aws_ecs_task_definition.this[f].container_definitions) : c if c.name == "pdr-keys"]).essential == false
    && one([for c in jsondecode(aws_ecs_task_definition.this[f].container_definitions) : c if c.name == "pdr-keys"]).user == "10001"])
    error_message = "the init container is not essential (it exits) and runs as the reading user"
  }
  # Each key family has its own execution role; the general families keep the shared one.
  assert {
    condition     = aws_ecs_task_definition.this["smart-security"].execution_role_arn == "arn:aws:iam::111111111111:role/pdr/exec-smart-security" && aws_ecs_task_definition.this["pipeline"].execution_role_arn == var.execution_role_arn
    error_message = "execution roles per key family"
  }
  # The writer has no init container and no secret; it stores the keys with its task role.
  assert {
    condition     = length(jsondecode(aws_ecs_task_definition.this["smart-clients"].container_definitions)) == 1 && contains([for e in jsondecode(aws_ecs_task_definition.this["smart-clients"].container_definitions)[0].environment : e.name], "PDR_SMART_SECRETS")
    error_message = "the writer runs alone, with the secrets' ARNs (not their values)"
  }
  assert {
    condition     = length([for c in jsondecode(aws_ecs_task_definition.this["pipeline"].container_definitions) : c if c.name == "pdr-keys"]) == 0 && [for v in aws_ecs_task_definition.this["pipeline"].volume : v.name] == ["scratch"]
    error_message = "the pipeline family gets no key"
  }
}

run "key_family_needs_its_execution_role" {
  command = plan
  variables {
    task_role_arns    = { "task-smart-security" = "arn:aws:iam::111111111111:role/pdr/security" }
    smart_secret_arns = { for k in keys(jsondecode(file("../../../smart-keys.json")).secrets) : k => "arn:aws:secretsmanager:us-east-1:111111111111:secret:x-${k}" }
    log_group_names   = { "smart-security" = "/s" }
    families = {
      "smart-security" = { image = "registry.example/pipeline@sha256:0000000000000000000000000000000000000000000000000000000000000000", cpu = 1024, memory = 4096 }
    }
  }
  expect_failures = [aws_ecs_task_definition.this]
}

run "workload_settings_reach_the_pipeline_only" {
  command = plan

  variables {
    workload = {
      environment = { DBT_TARGET = "s3", LAKEHOUSE_DATA_PATH = "s3://lakehouse-bucket/lakehouse", LEGACY_PG_HOST = "db.example" }
      secrets     = { LEGACY_PG_PASSWORD = "arn:aws:secretsmanager:us-east-1:111111111111:secret:rds-x:password::" }
    }
  }

  assert {
    condition     = contains([for e in jsondecode(aws_ecs_task_definition.this["pipeline"].container_definitions)[0].environment : e.name], "LAKEHOUSE_DATA_PATH")
    error_message = "the pipeline receives the workload environment"
  }
  assert {
    condition     = [for s in jsondecode(aws_ecs_task_definition.this["pipeline"].container_definitions)[0].secrets : s.name] == ["LEGACY_PG_PASSWORD"]
    error_message = "the pipeline receives the database secrets by reference"
  }
  assert {
    condition     = !contains([for e in jsondecode(aws_ecs_task_definition.this["api"].container_definitions)[0].environment : e.name], "LAKEHOUSE_DATA_PATH") && length(jsondecode(aws_ecs_task_definition.this["api"].container_definitions)[0].secrets) == 0
    error_message = "other families receive no workload settings"
  }
}

run "emulator_endpoint_refused" {
  command = plan

  variables {
    workload = { environment = { LAKEHOUSE_S3_ENDPOINT = "127.0.0.1:9000" } }
  }
  expect_failures = [var.workload]
}

run "emulator_target_refused" {
  command = plan

  variables {
    workload = { environment = { DBT_TARGET = "s3_emulator" } }
  }
  expect_failures = [var.workload]
}

run "a_name_is_a_value_or_a_secret" {
  command = plan

  variables {
    workload = { environment = { X = "1" }, secrets = { X = "arn:aws:secretsmanager:us-east-1:111111111111:secret:rds-x:password::" } }
  }
  expect_failures = [var.workload]
}

run "aws_endpoint_override_refused" {
  command = plan

  variables {
    workload = { environment = { AWS_ENDPOINT_URL_S3 = "http://127.0.0.1:9000" } }
  }
  expect_failures = [var.workload]
}
