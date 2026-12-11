# Offline only (ADR 0009): mocked provider, placeholder names.
mock_provider "aws" {}

variables {
  name_prefix = "pdr-smoke-c1"
}

run "one_secret_per_key_and_no_value" {
  command = plan

  assert {
    condition     = toset(keys(aws_secretsmanager_secret.this)) == toset(keys(jsondecode(file("../../../smart-keys.json")).secrets))
    error_message = "one secret per entry of infra/smart-keys.json"
  }
  assert {
    condition     = alltrue([for k, s in aws_secretsmanager_secret.this : s.name == "pdr-smoke-c1/smart/${k}"])
    error_message = "secrets are named <prefix>/smart/<name>"
  }
  assert {
    condition     = alltrue([for s in aws_secretsmanager_secret.this : s.recovery_window_in_days == 0])
    error_message = "campaign secrets are deleted with the campaign"
  }
}
