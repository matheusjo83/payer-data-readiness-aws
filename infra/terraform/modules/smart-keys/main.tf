# The SMART client keys' secrets (A-58, D-68): one Secrets Manager secret per entry of
# infra/smart-keys.json, named <prefix>/smart/<name>. Terraform creates the secrets only, never a
# version: no key (and no placeholder) is ever in the configuration or the state. The writer task
# (fhir-clients, family smart-clients) stores the keys; ECS injects them into the init container of
# the families that need them (modules/iam-campaign, modules/ecs). A task whose secret has no value
# yet does not start.

locals {
  spec = jsondecode(file("${path.module}/../../../smart-keys.json"))
}

resource "aws_secretsmanager_secret" "this" {
  for_each    = local.spec.secrets
  name        = "${var.name_prefix}/smart/${each.key}"
  description = "SMART client key ${each.key} (written by the fhir-clients task; A-58)"
  # Ephemeral campaign (ADR 0007): deleted with the campaign, no recovery window to wait out.
  recovery_window_in_days = 0

  # checkov:skip=CKV_AWS_149: AWS managed key aws/secretsmanager by decision D-14; customer managed keys only in production-like projections
  # checkov:skip=CKV2_AWS_57: not rotated by a Lambda; a key is replaced by the writer task or by the planned rotation in docs/15, section 10
}
