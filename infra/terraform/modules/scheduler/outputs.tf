output "schedule_names" {
  description = "Schedule names."
  value       = [for s in aws_scheduler_schedule.this : s.name]
}
