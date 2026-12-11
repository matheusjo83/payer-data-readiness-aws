# Account and region guard (ADR 0007). allowed_account_ids stops a real provider in the wrong
# account; these preconditions make the same check visible in plans and testable with mocks.

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

resource "terraform_data" "account_guard" {
  input = {
    account_id = data.aws_caller_identity.current.account_id
    region     = data.aws_region.current.region
  }

  lifecycle {
    precondition {
      condition     = data.aws_caller_identity.current.account_id == var.account_id
      error_message = "The credentials belong to a different AWS account than account_id."
    }
    precondition {
      condition     = data.aws_region.current.region == var.region
      error_message = "The provider region differs from the region variable."
    }
  }
}

# A-81: with require_persistent_images, every task image is a digest reference to the persistent
# registry (never a tag such as latest) and the per-campaign repositories are not created.
resource "terraform_data" "image_guard" {
  count = var.require_persistent_images ? 1 : 0
  input = sort(keys(var.task_images))

  lifecycle {
    precondition {
      condition     = length(var.image_repository_arns) > 0
      error_message = "require_persistent_images needs image_repository_arns from the guardrails root (A-81)."
    }
    precondition {
      condition = length(var.task_images) > 0 && alltrue([for f, img in var.task_images :
      can(regex("^[0-9]{12}\\.dkr\\.ecr\\.us-east-1\\.amazonaws\\.com/pdr-images/[a-z][a-z0-9-]*@sha256:[0-9a-f]{64}$", img))])
      error_message = "Every task image must be pdr-images/<image>@sha256:<digest> in this account's us-east-1 registry (A-81: digest only, never a tag)."
    }
    precondition {
      condition = alltrue([for f, img in var.task_images :
      contains(keys(var.image_repository_arns), try(regex("/pdr-images/([a-z][a-z0-9-]*)[@:]", img)[0], ""))])
      error_message = "Every task image must come from a repository listed in image_repository_arns."
    }
  }
}
