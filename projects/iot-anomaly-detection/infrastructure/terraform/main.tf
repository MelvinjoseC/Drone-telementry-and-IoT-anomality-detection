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

# ── 1. KMS Customer Managed Key for IoT Data Encryption ────────────────────
resource "aws_kms_key" "sensor_key" {
  description             = "KMS CMK for IoT Sensor DynamoDB, SNS, and SQS Encryption"
  deletion_window_in_days = 14
  enable_key_rotation     = true

  tags = {
    Environment = var.environment
    Project     = "IoT-Anomaly-Detection"
  }
}

resource "aws_kms_alias" "sensor_key_alias" {
  name          = "alias/iot-anomaly-sensor-key"
  target_key_id = aws_kms_key.sensor_key.key_id
}

# ── 2. SQS Dead Letter Queue (DLQ) ─────────────────────────────────────────
resource "aws_sqs_queue" "sensor_dlq" {
  name                      = "iot-sensor-anomaly-dlq"
  message_retention_seconds = 1209600 # 14 days
  kms_master_key_id         = aws_kms_key.sensor_key.id

  tags = {
    Environment = var.environment
    Project     = "IoT-Anomaly-Detection"
  }
}

# ── 3. DynamoDB Table with Point-in-Time Recovery & KMS ────────────────────
resource "aws_dynamodb_table" "sensor_readings" {
  name         = var.dynamodb_table_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "device_id"
  range_key    = "timestamp"

  attribute {
    name = "device_id"
    type = "S"
  }

  attribute {
    name = "timestamp"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled     = true
    kms_key_arn = aws_kms_key.sensor_key.arn
  }

  ttl {
    attribute_name = "ttl_expiry"
    enabled        = true
  }

  tags = {
    Environment = var.environment
    Project     = "IoT-Anomaly-Detection"
  }
}

# ── 4. SNS Topic for Anomaly Alerts with KMS Encryption ────────────────────
resource "aws_sns_topic" "sensor_alerts" {
  name              = var.sns_topic_name
  kms_master_key_id = aws_kms_key.sensor_key.id

  tags = {
    Environment = var.environment
    Project     = "IoT-Anomaly-Detection"
  }
}

# ── 5. IAM Role and Policies for Lambda Function ──────────────────────────
resource "aws_iam_role" "lambda_role" {
  name = "iot-anomaly-detection-lambda-role"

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
  name        = "iot-anomaly-detection-lambda-policy"
  description = "Allows IoT Anomaly Lambda to access DynamoDB, SNS, SQS DLQ, KMS, and CloudWatch"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:GetItem",
          "dynamodb:Query"
        ]
        Resource = aws_dynamodb_table.sensor_readings.arn
      },
      {
        Effect = "Allow"
        Action = [
          "sns:Publish"
        ]
        Resource = aws_sns_topic.sensor_alerts.arn
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:SendMessage"
        ]
        Resource = aws_sqs_queue.sensor_dlq.arn
      },
      {
        Effect = "Allow"
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:GenerateDataKey"
        ]
        Resource = aws_kms_key.sensor_key.arn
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

resource "aws_lambda_function" "anomaly_detector" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = "iot-anomaly-detector"
  role             = aws_iam_role.lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  runtime          = "python3.11"
  timeout          = 15

  tracing_config {
    mode = "Active"
  }

  environment {
    variables = {
      DYNAMODB_TABLE = aws_dynamodb_table.sensor_readings.name
      SNS_TOPIC_ARN  = aws_sns_topic.sensor_alerts.arn
      ENVIRONMENT    = var.environment
      DLQ_URL        = aws_sqs_queue.sensor_dlq.url
    }
  }

  tags = {
    Environment = var.environment
    Project     = "IoT-Anomaly-Detection"
  }
}

resource "aws_cloudwatch_log_group" "lambda_logs" {
  name              = "/aws/lambda/${aws_lambda_function.anomaly_detector.function_name}"
  retention_in_days = 14
}

# ── 7. CloudWatch Alarms for Health Monitoring ────────────────────────────
resource "aws_cloudwatch_metric_alarm" "sensor_lambda_errors" {
  alarm_name          = "iot-sensor-lambda-errors"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "Errors"
  namespace           = "AWS/Lambda"
  period              = 60
  statistic           = "Sum"
  threshold           = 2
  alarm_description   = "Alarm when IoT Anomaly Detection Lambda encounters unhandled exceptions."
  dimensions = {
    FunctionName = aws_lambda_function.anomaly_detector.function_name
  }
}

# ── 8. AWS IoT Topic Rule ─────────────────────────────────────────────────
resource "aws_iot_topic_rule" "iot_anomaly_rule" {
  name        = "iot_anomaly_detection_rule"
  description = "Routes MQTT environmental sensor telemetry to anomaly Lambda with DLQ fallback"
  enabled     = true
  sql         = "SELECT * FROM 'sensors/environment'"
  sql_version = "2016-03-23"

  lambda {
    function_arn = aws_lambda_function.anomaly_detector.arn
  }

  error_action {
    sqs {
      queue_url = aws_sqs_queue.sensor_dlq.url
      role_arn  = aws_iam_role.lambda_role.arn
      use_base64 = false
    }
  }
}

# ── 9. Lambda Permission for IoT Core Rule invocation ─────────────────────
resource "aws_lambda_permission" "allow_iot_core" {
  statement_id  = "AllowExecutionFromIoTCore"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.anomaly_detector.function_name
  principal     = "iot.amazonaws.com"
  source_arn    = aws_iot_topic_rule.iot_anomaly_rule.arn
}
