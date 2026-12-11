provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = module.context.tags
  }
}

# A-70: no default_tags. Used only for the campaign VPC's default security group
# (modules/network), which must stay untagged (G2: EC2 tags only at creation).
provider "aws" {
  alias               = "untagged"
  region              = var.region
  allowed_account_ids = [var.account_id]
}
