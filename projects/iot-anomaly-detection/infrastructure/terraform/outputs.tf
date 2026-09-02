output "dynamodb_table_name" {
  description = "Name of the DynamoDB table storing sensor telemetry"
  value       = aws_dynamodb_table.sensor_readings.name
}

output "dynamodb_table_arn" {
  description = "ARN of the DynamoDB table storing sensor telemetry"
  value       = aws_dynamodb_table.sensor_readings.arn
}

output "sns_topic_arn" {
  description = "ARN of the SNS topic for anomaly alerts"
  value       = aws_sns_topic.sensor_alerts.arn
}

output "lambda_function_arn" {
  description = "ARN of the IoT Anomaly Lambda Detector"
  value       = aws_lambda_function.anomaly_detector.arn
}

output "dlq_url" {
  description = "SQS Dead Letter Queue URL for failed IoT rule actions"
  value       = aws_sqs_queue.sensor_dlq.url
}

output "kms_key_arn" {
  description = "KMS Customer Managed Key ARN for encryption"
  value       = aws_kms_key.sensor_key.arn
}
