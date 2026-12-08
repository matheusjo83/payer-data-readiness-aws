# Offline only (ADR 0009).
mock_provider "aws" {}

variables {
  name_prefix       = "pdr-smoke-c1"
  subnet_ids        = ["subnet-a", "subnet-b"]
  security_group_id = "sg-db"
}

run "experiment_databases" {
  command = plan

  assert {
    condition = alltrue([for d in aws_db_instance.this :
    !d.publicly_accessible && d.storage_encrypted && d.manage_master_user_password && d.engine == "postgres" && d.engine_version == "16"])
    error_message = "databases must be private, encrypted, PostgreSQL 16 with an RDS-managed password"
  }
  assert {
    condition = alltrue([for d in aws_db_instance.this :
    d.skip_final_snapshot && d.delete_automated_backups && !d.deletion_protection && d.backup_retention_period == 0 && !d.multi_az])
    error_message = "experiment databases must be destroyable without leftovers and single-AZ"
  }
  assert {
    condition     = aws_db_instance.this["legacy"].db_name == "payer_legacy" && aws_db_instance.this["catalog"].db_name == "lakehouse"
    error_message = "database names must be upstream's: its SQL names payer_legacy and lakehouse"
  }
  assert {
    condition     = alltrue([for d in aws_db_instance.this : d.password == null])
    error_message = "no password may be set in Terraform"
  }
  assert {
    condition = alltrue([for g in [aws_db_parameter_group.legacy, aws_db_parameter_group.catalog] :
    anytrue([for p in g.parameter : p.name == "rds.force_ssl" && p.value == "1"])])
    error_message = "TLS must be forced on both databases"
  }
  assert {
    condition     = anytrue([for p in aws_db_parameter_group.legacy.parameter : p.name == "rds.logical_replication" && p.value == "1"]) && !anytrue([for p in aws_db_parameter_group.catalog.parameter : p.name == "rds.logical_replication"])
    error_message = "logical replication only on the legacy source"
  }
  assert {
    condition     = anytrue([for p in aws_db_parameter_group.legacy.parameter : p.name == "max_slot_wal_keep_size" && p.value == "1024"])
    error_message = "replication slots must not be able to fill the disk"
  }
}

run "persistent_mode" {
  command = plan
  variables { ephemeral = false }

  assert {
    condition     = alltrue([for d in aws_db_instance.this : d.deletion_protection && !d.skip_final_snapshot])
    error_message = "non-ephemeral databases keep deletion protection and a final snapshot"
  }
}

run "rejects_unpriced_class" {
  command = plan
  variables {
    instances = {
      legacy  = { instance_class = "db.r7g.4xlarge", storage_gb = 20 }
      catalog = { instance_class = "db.t4g.small", storage_gb = 20 }
    }
  }
  expect_failures = [var.instances]
}

run "rejects_other_engine_version" {
  command = plan
  variables { engine_version = "17" }
  expect_failures = [var.engine_version]
}
