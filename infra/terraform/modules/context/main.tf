# Naming and tagging shared by every resource (ADR 0007): pdr-<env>-<experiment id>-<component>.
# No resources: the outputs feed the provider's default_tags and each module's names.

locals {
  name_prefix = "pdr-${var.environment}-${var.experiment_id}"
  tags = {
    "pdr:project"       = "payer-data-readiness"
    "pdr:environment"   = var.environment
    "pdr:experiment-id" = var.experiment_id
    "pdr:deployment-id" = var.deployment_id
    "pdr:release"       = var.release
    "pdr:upstream"      = var.upstream
    "pdr:expires-at"    = var.expires_at
    "pdr:owner"         = var.owner
    "pdr:managed-by"    = "terraform"
    "pdr:cost-center"   = var.cost_center
  }
}
