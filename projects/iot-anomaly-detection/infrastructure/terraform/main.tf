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

# 1. DynamoDB Table for Sensor Readings
resource "aws_dynamodb_table" "sensor_readings" {
  name           = var.dynamodb_table_name
  billing_mode   = "PAY_PER_REQUEST"
  hash_key       = "device_id"
  range_key      = "timestamp"

  attribute {
    name = "device_id"
    type = "S"
  }

  attribute {
    name = "timestamp"
    type = "S"
  }

  tags = {
    Environment = var.environment
    Project     = "IoT-Anomaly-Detection"
  }
}

# 2. SNS Topic for Anomaly Alerts
resource "aws_sns_topic" "sensor_alerts" {
  name = var.sns_topic_name
  tags = {
    Environment = var.environment
    Project     = "IoT-Anomaly-Detection"
  }
}

# 3. IAM Role for Lambda Function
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

# IAM Policy to allow Lambda to write to DynamoDB, publish to SNS, and log to CloudWatch
resource "aws_iam_policy" "lambda_policy" {
  name        = "iot-anomaly-detection-lambda-policy"
  description = "Allows IoT Anomaly Lambda to access DynamoDB, SNS, and CloudWatch"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:UpdateItem"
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
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "lambda_policy_attach" {
  role       = aws_iam_role.lambda_role.name
  policy_arn = aws_iam_policy.lambda_policy.arn
}

# 4. Lambda Function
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

  environment {
    variables = {
      DYNAMODB_TABLE = aws_dynamodb_table.sensor_readings.name
      SNS_TOPIC_ARN  = aws_sns_topic.sensor_alerts.arn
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

# 5. AWS IoT Topic Rule
resource "aws_iot_topic_rule" "iot_anomaly_rule" {
  name        = "iot_anomaly_detection_rule"
  description = "Routes MQTT environmental sensor telemetry to anomaly Lambda"
  enabled     = true
  sql         = "SELECT * FROM 'sensors/environment'"
  sql_version = "2016-03-23"

  lambda {
    function_arn = aws_lambda_function.anomaly_detector.arn
  }
}

# 6. Lambda Permission for IoT Core Rule invocation
resource "aws_lambda_permission" "allow_iot_core" {
  statement_id  = "AllowExecutionFromIoTCore"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.anomaly_detector.function_name
  principal     = "iot.amazonaws.com"
  source_arn    = aws_iot_topic_rule.iot_anomaly_rule.arn
}
