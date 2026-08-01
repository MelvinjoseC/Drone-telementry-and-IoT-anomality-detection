output "dynamodb_table_arn" {
  value       = aws_dynamodb_table.sensor_readings.arn
  description = "DynamoDB table ARN"
}

output "sns_topic_arn" {
  value       = aws_sns_topic.sensor_alerts.arn
  description = "SNS Topic ARN"
}

output "lambda_arn" {
  value       = aws_lambda_function.anomaly_detector.arn
  description = "Lambda Function ARN"
}

output "iot_rule_arn" {
  value       = aws_iot_topic_rule.iot_anomaly_rule.arn
  description = "AWS IoT Core Rule ARN"
}
