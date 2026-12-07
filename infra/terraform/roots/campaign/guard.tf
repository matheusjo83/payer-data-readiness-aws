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
