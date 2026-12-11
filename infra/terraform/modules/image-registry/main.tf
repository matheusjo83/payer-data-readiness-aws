# Persistent image registry (A-81, approved in concept by the owner on 2026-12-11): pdr-images/<image>.
# Kept between campaigns; published only by publish.yml (pdr-github-publish, environment aws-publish);
# pulled by digest by the campaign task execution role. Protected from every campaign role, the
# cleanup and the watchdog by name (shared guardrail deny DenyImageRegistryChanges) and by the tag
# pdr:lifecycle = permanent (DenyPermanentRemoval). Its retirement is a separate, authorized
# procedure (docs/26-image-registry.md, section 7): prevent_destroy must be removed by a reviewed
# change first.

resource "aws_ecr_repository" "this" {
  for_each             = var.images
  name                 = "pdr-images/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }

  tags = {
    "pdr:lifecycle" = "permanent"
    "pdr:component" = "image-registry"
  }

  lifecycle {
    prevent_destroy = true
  }

  # checkov:skip=CKV_AWS_136: AES-256 (SSE) by decision D-14; no customer-managed KMS key
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Expire untagged images (failed or superseded pushes) after one day"
        selection    = { tagStatus = "untagged", countType = "sinceImagePushed", countUnit = "days", countNumber = 1 }
        action       = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Keep the most recent release images (tags v*)"
        selection    = { tagStatus = "tagged", tagPrefixList = ["v"], countType = "imageCountMoreThan", countNumber = var.keep_releases }
        action       = { type = "expire" }
      },
      {
        rulePriority = 3
        description  = "Expire any other tagged image (manual or candidate builds) after the review window"
        selection    = { tagStatus = "any", countType = "sinceImagePushed", countUnit = "days", countNumber = var.candidate_days }
        action       = { type = "expire" }
      },
    ]
  })
}
