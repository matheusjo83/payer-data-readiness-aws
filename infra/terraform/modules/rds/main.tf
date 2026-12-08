locals {
  # Upstream v3.5.0 names its databases in SQL (scale_benchmark.py: pg_database_size('payer_legacy'),
  # pg_database_size('lakehouse')), so the RDS databases must carry the same names (found in v0.3.0).
  database_names = {
    legacy  = "payer_legacy"
    catalog = "lakehouse"
  }
}

# The two upstream PostgreSQL 16 databases on RDS (item 0.2-07, ADR 0005). Private only, storage
# encrypted with the AWS managed key (D-14), TLS forced, master password managed by RDS in
# Secrets Manager (never in Terraform state), destroyable without leftovers in experiments.
# The legacy source has logical replication for the CDC path (wal2json availability on RDS is
# risk R-01, verifiable only on AWS).

resource "aws_db_subnet_group" "this" {
  name       = "${var.name_prefix}-db"
  subnet_ids = var.subnet_ids
}

# Static parameter blocks (rather than a dynamic block) so that scanners can read them too.
resource "aws_db_parameter_group" "legacy" {
  name   = "${var.name_prefix}-legacy-pg16"
  family = "postgres16"

  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot"
  }
  parameter {
    name         = "rds.logical_replication"
    value        = "1"
    apply_method = "pending-reboot"
  }
  parameter {
    name         = "max_slot_wal_keep_size" # MB: a lost replication slot cannot fill the disk
    value        = "1024"
    apply_method = "immediate"
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_db_parameter_group" "catalog" {
  name   = "${var.name_prefix}-catalog-pg16"
  family = "postgres16"

  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot"
  }

  lifecycle {
    create_before_destroy = true
  }
}

locals {
  parameter_groups = {
    legacy  = aws_db_parameter_group.legacy.name
    catalog = aws_db_parameter_group.catalog.name
  }
}

resource "aws_db_instance" "this" {
  for_each = var.instances

  identifier     = "${var.name_prefix}-${each.key}"
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = each.value.instance_class
  db_name        = local.database_names[each.key]
  username       = "pdr_admin"

  manage_master_user_password = true

  allocated_storage = each.value.storage_gb
  storage_type      = "gp3"
  storage_encrypted = true

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [var.security_group_id]
  parameter_group_name   = local.parameter_groups[each.key]
  publicly_accessible    = false
  multi_az               = var.multi_az

  backup_retention_period    = var.backup_retention_days
  skip_final_snapshot        = var.ephemeral
  delete_automated_backups   = var.ephemeral
  deletion_protection        = !var.ephemeral
  copy_tags_to_snapshot      = true
  auto_minor_version_upgrade = true
  apply_immediately          = var.ephemeral

  tags = { Name = "${var.name_prefix}-${each.key}", "pdr:database" = each.key }

  # checkov:skip=CKV_AWS_293: deletion protection off in experiments by design (ephemeral, ADR 0008); on when ephemeral = false
  # checkov:skip=CKV_AWS_157: Multi-AZ only in the ha profile (cost); experiments are single-AZ by decision
  # checkov:skip=CKV_AWS_118: enhanced monitoring off (extra cost); CloudWatch basic metrics are collected
  # checkov:skip=CKV_AWS_353: Performance Insights off; free tier is never assumed (D-06) and the benchmark records its own metrics
  # checkov:skip=CKV_AWS_354: Performance Insights off (see CKV_AWS_353)
  # checkov:skip=CKV_AWS_161: IAM database authentication not used; credentials come from the RDS-managed secret
  # checkov:skip=CKV_AWS_129: PostgreSQL log export off (ingestion cost); enabled per experiment if needed
  # checkov:skip=CKV_AWS_133: no backups in ephemeral experiments (backup_retention_days 0 by default)
  # checkov:skip=CKV2_AWS_30: query logging off (ingestion cost); see CKV_AWS_129
}
