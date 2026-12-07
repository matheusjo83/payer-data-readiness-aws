output "bucket_names" {
  description = "Bucket names by purpose (input, lakehouse, evidence)."
  value       = { for k, b in aws_s3_bucket.this : k => b.bucket }
}

output "bucket_arns" {
  description = "Bucket ARNs by purpose, for IAM policies."
  value       = { for k, b in aws_s3_bucket.this : k => b.arn }
}
