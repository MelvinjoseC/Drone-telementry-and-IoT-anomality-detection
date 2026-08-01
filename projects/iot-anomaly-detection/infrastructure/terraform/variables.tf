variable "aws_region" {
  type        = string
  description = "AWS region for resources"
  default     = "us-east-1"
}

variable "environment" {
  type        = string
  description = "Deployment environment"
  default     = "dev"
}

variable "dynamodb_table_name" {
  type        = string
  description = "DynamoDB table name"
  default     = "SensorReadings"
}

variable "sns_topic_name" {
  type        = string
  description = "SNS Topic name for alerts"
  default     = "SensorAnomalyAlerts"
}
