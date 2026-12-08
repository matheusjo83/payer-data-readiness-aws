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

module "iam" {
  source = "../../modules/iam-guardrails"

  account_id = var.account_id
  region     = var.region
}

module "budget_guardrails" {
  source = "../../modules/budget-guardrails"

  account_id        = var.account_id
  watchdog_role_arn = module.iam.watchdog_role_arn
}
