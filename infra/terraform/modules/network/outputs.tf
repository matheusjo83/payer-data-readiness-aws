output "vpc_id" {
  description = "VPC ID."
  value       = aws_vpc.this.id
}

output "vpc_cidr" {
  description = "VPC CIDR block."
  value       = aws_vpc.this.cidr_block
}

output "public_subnet_id" {
  description = "Subnet of the ECS tasks (public IP, no inbound rule)."
  value       = aws_subnet.public.id
}

output "private_subnet_ids" {
  description = "Subnets of the RDS instances (no internet route unless enable_nat)."
  value       = aws_subnet.private[*].id
}

output "nat_enabled" {
  description = "Whether a NAT gateway is created."
  value       = var.enable_nat
}
