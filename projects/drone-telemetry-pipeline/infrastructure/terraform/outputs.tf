output "kinesis_stream_arn" {
  value       = aws_kinesis_stream.drone_stream.arn
  description = "Kinesis Stream ARN"
}

output "s3_bucket_arn" {
  value       = aws_s3_bucket.telemetry_bucket.arn
  description = "S3 Bucket ARN"
}

output "lambda_arn" {
  value       = aws_lambda_function.telemetry_processor.arn
  description = "Lambda Function ARN"
}

output "iot_rule_arn" {
  value       = aws_iot_topic_rule.iot_kinesis_rule.arn
  description = "AWS IoT Core Kinesis Routing Rule ARN"
}
