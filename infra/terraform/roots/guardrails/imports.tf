# Adoption of the hand-made GitHub OIDC provider (D-73 proposed; procedure and checks in
# docs/17-oidc-iam-roles.md section 8). Off by default: offline tests and plans never import.
import {
  for_each = var.import_existing_oidc_provider ? toset(["github"]) : toset([])
  to       = module.iam.aws_iam_openid_connect_provider.github
  id       = "arn:aws:iam::${var.account_id}:oidc-provider/token.actions.githubusercontent.com"
}
