terraform {
  required_version = "~> 1.17.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # Partial configuration (D-25): bucket, key and region are supplied at deploy time with
  # -backend-config and never committed. Offline runs use `terraform init -backend=false`.
  backend "s3" {
    use_lockfile = true
    encrypt      = true
  }
}
