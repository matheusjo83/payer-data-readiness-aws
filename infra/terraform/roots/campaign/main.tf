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
