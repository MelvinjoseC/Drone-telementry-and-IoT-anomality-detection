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

variable "kinesis_stream_name" {
  type        = string
  description = "Kinesis Data Stream name"
  default     = "DroneDataStream"
}

variable "s3_bucket_name" {
  type        = string
  description = "S3 bucket name to store telemetry"
  default     = "drone-telemetry-data-dev"
}
