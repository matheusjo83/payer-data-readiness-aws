# Plans the campaign root for a deployment profile with mocked providers (ADR 0009). Run once per
# profile by tools/terraform/check.sh with -var-file; deploy-time inputs are placeholders here.

mock_provider "aws" {
  override_data {
    target = data.aws_caller_identity.current
    values = { account_id = "111111111111" }
  }
  override_data {
    target = data.aws_region.current
    values = { region = "us-east-1" }
  }
}

# A-70: the provider alias without default_tags (the default security group only).
mock_provider "aws" {
  alias = "untagged"
}

# Values the state machine definitions embed, known at plan so their rendering can be asserted.
override_resource {
  target          = module.ecs.aws_ecs_cluster.this
  override_during = plan
  values          = { arn = "arn:aws:ecs:us-east-1:111111111111:cluster/placeholder" }
}
override_resource {
  target          = module.ecs.aws_ecs_task_definition.this
  override_during = plan
  values          = { arn = "arn:aws:ecs:us-east-1:111111111111:task-definition/placeholder:1" }
}
override_resource {
  target          = module.network.aws_subnet.public
  override_during = plan
  values          = { id = "subnet-placeholder" }
}
override_resource {
  target          = module.security_groups.aws_security_group.tasks
  override_during = plan
  values          = { id = "sg-placeholder" }
}

variables {
  account_id          = "111111111111"
  experiment_id       = "profile-test"
  deployment_id       = "d-profile-test"
  release             = "v0.2.0"
  upstream            = "v3.5.0"
  owner               = "platform-lab"
  expires_at          = timeadd(timestamp(), "6h")
  alb_certificate_arn = "arn:aws:acm:us-east-1:111111111111:certificate/placeholder"
  alb_allowed_cidrs   = ["10.100.0.0/16"]
  task_images = {
    pipeline = "registry.example/pipeline@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    api      = "registry.example/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    utility  = "registry.example/utility@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    load     = "registry.example/load@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  }
}

run "profile_plans" {
  command = plan

  assert {
    condition = length(module.ecs.task_definition_arns) == length(var.task_sizes) + (contains(keys(var.task_sizes), "pipeline") ?
    length([for f in keys(jsondecode(file("../../../smart-keys.json")).families) : f if f != "api"]) : 0)
    error_message = "every sized family gets a task definition when its image is supplied, and the key families run at the pipeline's size"
  }
  assert {
    condition = alltrue([for name, d in module.step_functions.definitions : jsondecode(d).StartAt != "" &&
    !strcontains(d, "$${")])
    error_message = "every state machine definition renders with no placeholder left"
  }
  assert {
    condition     = length(module.step_functions.definitions) == length(var.state_machines)
    error_message = "every selected state machine is deployed"
  }
  assert {
    condition     = var.environment == "ha" || (!var.enable_nat && !var.enable_alb && !var.db_multi_az && var.db_ephemeral)
    error_message = "experiment profiles run without NAT, ALB or Multi-AZ, with ephemeral databases (D-13)"
  }
  assert {
    condition     = length(module.smart_keys.secret_arns) == length(jsondecode(file("../../../smart-keys.json")).secrets)
    error_message = "one secret per SMART client key (A-58)"
  }
}

run "b2_c1_workload_machines" {
  command = plan

  assert {
    condition = alltrue([for m in ["prepare", "lakehouse-full-refresh", "smart-key-writer"] : contains(keys(module.step_functions.definitions), m)]) && [
      for s in values(jsondecode(module.step_functions.definitions["prepare"]).States) : s.Parameters.Overrides.ContainerOverrides[0].Command[0]
    ] == ["pbm", "seed", "synthea"]
    error_message = "C1's machines are deployed by default; prepare runs seed, pbm and synthea (B2, D-89)"
  }
  assert {
    condition     = jsondecode(module.step_functions.definitions["smart-key-writer"]).States.FhirClients.Parameters.TaskDefinition == try(module.ecs.task_definition_arns["smart-clients"], "")
    error_message = "the key writer runs the SMART writer family's task definition (A-58, A-79)"
  }
}
