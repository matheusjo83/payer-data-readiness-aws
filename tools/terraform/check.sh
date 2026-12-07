#!/usr/bin/env bash
# Offline validation of every Terraform module and root (ADR 0009, D-22). No credentials and no
# AWS calls: providers are mocked in `terraform test`, backends are never initialized.
#
#   tools/terraform/check.sh          # requires tools/terraform/install.sh (or the tools on PATH)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TF="$ROOT/infra/terraform"
export PATH="$ROOT/.tools/bin:$PATH"
export TF_PLUGIN_CACHE_DIR="${TF_PLUGIN_CACHE_DIR:-$ROOT/.tools/plugin-cache}"
export TF_IN_AUTOMATION=1 CHECKPOINT_DISABLE=1
mkdir -p "$TF_PLUGIN_CACHE_DIR"

# Refuse to run with AWS credentials in the environment: nothing here needs them.
for v in AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE; do
  if [[ -n "${!v:-}" ]]; then echo "refusing to run with $v set" >&2; exit 1; fi
done

echo "== terraform fmt"
terraform -chdir="$TF" fmt -check -recursive -diff

for dir in "$TF"/modules/* "$TF"/roots/*; do
  rel="${dir#"$ROOT"/}"
  echo "== $rel"
  terraform -chdir="$dir" init -backend=false -input=false -no-color >/dev/null
  terraform -chdir="$dir" validate -no-color
  if [[ -d "$dir/tests" ]]; then
    terraform -chdir="$dir" test -no-color
  fi
done

echo "== tflint"
export TFLINT_PLUGIN_DIR="$ROOT/.tools/tflint-plugins"
tflint --chdir="$TF" --config="$TF/.tflint.hcl" --init >/dev/null
tflint --chdir="$TF" --config="$TF/.tflint.hcl" --recursive --no-color

echo "== checkov"
checkov --config-file "$TF/.checkov.yaml" --directory "$TF"
