terraform {
  required_version = ">= 1.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# ── 1. KMS Customer Managed Key for Telemetry Encryption ───────────────────
resource "aws_kms_key" "telemetry_key" {
  description             = "KMS CMK for Drone Telemetry S3 & SQS Encryption"
  deletion_window_in_days = 14
  enable_key_rotation     = true

  tags = {
    Environment = var.environment
    Project     = "Drone-Telemetry-Pipeline"
  }
}

resource "aws_kms_alias" "telemetry_key_alias" {
  name          = "alias/drone-telemetry-key"
  target_key_id = aws_kms_key.telemetry_key.key_id
}

# ── 2. SQS Dead Letter Queue (DLQ) for Failed Records ──────────────────────
resource "aws_sqs_queue" "drone_dlq" {
  name                      = "drone-telemetry-dlq"
  message_retention_seconds = 1209600 # 14 days
  kms_master_key_id         = aws_kms_key.telemetry_key.id

  tags = {
    Environment = var.environment
    Project     = "Drone-Telemetry-Pipeline"
  }
}

# ── 3. Kinesis Data Stream ────────────────────────────────────────────────
resource "aws_kinesis_stream" "drone_stream" {
  name             = var.kinesis_stream_name
  shard_count      = 1
  retention_period = 24

  encryption_type = "KMS"
  kms_key_id      = aws_kms_key.telemetry_key.arn

  tags = {
    Environment = var.environment
    Project     = "Drone-Telemetry-Pipeline"
  }
}

# ── 4. S3 Bucket for Raw and Processed Telemetry Data Lake ────────────────
resource "aws_s3_bucket" "telemetry_bucket" {
  bucket        = var.s3_bucket_name
  force_destroy = true

  tags = {
    Environment = var.environment
    Project     = "Drone-Telemetry-Pipeline"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "telemetry_encryption" {
  bucket = aws_s3_bucket.telemetry_bucket.id

  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.telemetry_key.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "telemetry_lifecycle" {
  bucket = aws_s3_bucket.telemetry_bucket.id

  rule {
    id     = "archive-telemetry"
    status = "Enabled"

    transition {
      days          = 90
      storage_class = "GLACIER"
    }

    expiration {
      days = 365
    }
  }
}

resource "aws_s3_bucket_public_access_block" "block_public" {
  bucket                  = aws_s3_bucket.telemetry_bucket.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ── 5. IAM Role and Policies for Lambda Function ──────────────────────────
resource "aws_iam_role" "lambda_role" {
  name = "drone-telemetry-lambda-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_policy" "lambda_policy" {
  name        = "drone-telemetry-lambda-policy"
  description = "Allows Drone Telemetry Lambda to access Kinesis, S3, SQS DLQ, KMS, and CloudWatch"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "kinesis:GetRecords",
          "kinesis:GetShardIterator",
          "kinesis:DescribeStream",
          "kinesis:ListShards"
        ]
        Resource = aws_kinesis_stream.drone_stream.arn
      },
      {
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject"
        ]
        Resource = "${aws_s3_bucket.telemetry_bucket.arn}/*"
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:SendMessage"
        ]
        Resource = aws_sqs_queue.drone_dlq.arn
      },
      {
        Effect = "Allow"
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:GenerateDataKey"
        ]
        Resource = aws_kms_key.telemetry_key.arn
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents",
          "xray:PutTraceSegments",
          "xray:PutTelemetryRecords"
        ]
        Resource = "*"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "lambda_policy_attach" {
  role       = aws_iam_role.lambda_role.name
  policy_arn = aws_iam_policy.lambda_policy.arn
}

# ── 6. Lambda Function ────────────────────────────────────────────────────
data "archive_file" "lambda_zip" {
  type        = "zip"
  source_file = "${path.module}/../../lambda/lambda_function.py"
  output_path = "${path.module}/lambda_function.zip"
}

resource "aws_lambda_function" "telemetry_processor" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = "drone-telemetry-processor"
  role             = aws_iam_role.lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  runtime          = "python3.11"
  timeout          = 30

  tracing_config {
    mode = "Active"
  }

  environment {
    variables = {
      S3_BUCKET   = aws_s3_bucket.telemetry_bucket.id
      ENVIRONMENT = var.environment
      DLQ_URL     = aws_sqs_queue.drone_dlq.url
    }
  }

  tags = {
    Environment = var.environment
    Project     = "Drone-Telemetry-Pipeline"
  }
}

resource "aws_cloudwatch_log_group" "lambda_logs" {
  name              = "/aws/lambda/${aws_lambda_function.telemetry_processor.function_name}"
  retention_in_days = 14
}

# Kinesis Event Source Mapping with DLQ failure destination
resource "aws_lambda_event_source_mapping" "kinesis_trigger" {
  event_source_arn  = aws_kinesis_stream.drone_stream.arn
  function_name     = aws_lambda_function.telemetry_processor.function_name
  starting_position = "LATEST"
  batch_size        = 100

  destination_config {
    on_failure {
      destination_arn = aws_sqs_queue.drone_dlq.arn
    }
  }
}

# ── 7. CloudWatch Alarms for High-Availability Monitoring ────────────────
resource "aws_cloudwatch_metric_alarm" "kinesis_iterator_age" {
  alarm_name          = "drone-kinesis-iterator-lag"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "GetRecords.IteratorAgeMilliseconds"
  namespace           = "AWS/Kinesis"
  period              = 60
  statistic           = "Maximum"
  threshold           = 60000 # 1 minute lag
  alarm_description   = "Alarm when Kinesis data stream processing latency exceeds 60 seconds."
  dimensions = {
    StreamName = aws_kinesis_stream.drone_stream.name
  }
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "drone-lambda-error-rate"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "Errors"
  namespace           = "AWS/Lambda"
  period              = 60
  statistic           = "Sum"
  threshold           = 3
  alarm_description   = "Alarm when Drone Telemetry Lambda records 3+ errors in a minute."
  dimensions = {
    FunctionName = aws_lambda_function.telemetry_processor.function_name
  }
}

# ── 8. AWS IoT Topic Rule to Kinesis ──────────────────────────────────────
resource "aws_iam_role" "iot_kinesis_role" {
  name = "iot-core-kinesis-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "iot.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "iot_kinesis_policy" {
  name = "iot-core-kinesis-policy"
  role = aws_iam_role.iot_kinesis_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "kinesis:PutRecord",
          "kinesis:PutRecords"
        ]
        Resource = aws_kinesis_stream.drone_stream.arn
      }
    ]
  })
}

resource "aws_iot_topic_rule" "iot_kinesis_rule" {
  name        = "iot_drone_telemetry_rule"
  description = "Routes MQTT drone flight telemetry to Kinesis Data Stream"
  enabled     = true
  sql         = "SELECT * FROM 'drones/telemetry'"
  sql_version = "2016-03-23"

  kinesis {
    stream_name   = aws_kinesis_stream.drone_stream.name
    partition_key = "$${drone_id}"
    role_arn      = aws_iam_role.iot_kinesis_role.arn
  }
}


# ── 11. AWS WAFv2 Web ACL for Ingestion Edge Protection ─────────────────────
resource "aws_wafv2_web_acl" "api_gateway_waf" {
  name        = "drone-telemetry-waf-acl"
  description = "Enterprise WAF protecting ingestion endpoints from DDoS and malicious injection"
  scope       = "REGIONAL"

  default_action {
    allow {}
  }

  rule {
    name     = "RateLimitPerIP"
    priority = 1

    action {
      block {}
    }

    statement {
      rate_based_statement {
        limit              = 2000
        aggregate_key_type = "IP"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "WAFRateLimitPerIP"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "DroneTelemetryWAFMetrics"
    sampled_requests_enabled   = true
  }

  tags = {
    Environment = var.environment
    Project     = "Drone-Telemetry-Pipeline"
  }
}

# ── 12. S3 VPC Gateway Endpoint for Zero-Egress Ingestion ───────────────────
resource "aws_vpc_endpoint" "s3_gateway_endpoint" {
  vpc_id            = "vpc-placeholder-id"
  service_name      = "com.amazonaws.${var.aws_region}.s3"
  vpc_endpoint_type = "Gateway"

  tags = {
    Name        = "drone-telemetry-s3-endpoint"
    Environment = var.environment
  }
}
