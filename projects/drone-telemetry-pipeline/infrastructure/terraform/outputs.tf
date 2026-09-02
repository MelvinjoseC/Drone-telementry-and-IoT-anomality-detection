output "kinesis_stream_arn" {
  description = "ARN of the Kinesis Data Stream for Drone Telemetry"
  value       = aws_kinesis_stream.drone_stream.arn
}

output "s3_bucket_name" {
  description = "Name of S3 Bucket storing partitioned telemetry"
  value       = aws_s3_bucket.telemetry_bucket.id
}

output "s3_bucket_arn" {
  description = "ARN of S3 Bucket storing partitioned telemetry"
  value       = aws_s3_bucket.telemetry_bucket.arn
}

output "lambda_function_arn" {
  description = "ARN of Drone Telemetry Lambda Processor"
  value       = aws_lambda_function.telemetry_processor.arn
}

output "dlq_url" {
  description = "SQS Dead Letter Queue URL for failed telemetry records"
  value       = aws_sqs_queue.drone_dlq.url
}

output "kms_key_arn" {
  description = "KMS Customer Managed Key ARN for data encryption"
  value       = aws_kms_key.telemetry_key.arn
}
