# Persistent guardrails root (ADR 0007): state bucket, OIDC role, budget, notifications, watchdog.
# Long-lived by design, so its expiry tag is a fixed far date rather than a campaign window.

module "context" {
  source = "../../modules/context"

  environment   = "standard"
  experiment_id = "guardrails"
  deployment_id = "guardrails"
  release       = var.release
  upstream      = var.upstream
  expires_at    = "2099-12-31T00:00:00Z"
  owner         = var.owner
}

# D1 (D-76): the account's default VPCs, denied to every GitHub role. Read at plan time with the
# owner's session; their IDs never enter the repository (only the plan and the state).
data "aws_vpcs" "default" {
  filter {
    name   = "is-default"
    values = ["true"]
  }
}

module "iam" {
  source = "../../modules/iam-guardrails"

  account_id        = var.account_id
  region            = var.region
  protected_vpc_ids = data.aws_vpcs.default.ids
}

module "budget_guardrails" {
  source = "../../modules/budget-guardrails"

  account_id        = var.account_id
  watchdog_role_arn = module.iam.watchdog_role_arn
}

# A-81: the persistent image registry (pdr-images/<image>), kept between campaigns.
module "image_registry" {
  source = "../../modules/image-registry"
}
