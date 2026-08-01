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

# 1. Kinesis Data Stream
resource "aws_kinesis_stream" "drone_stream" {
  name             = var.kinesis_stream_name
  shard_count      = 1
  retention_period = 24

  tags = {
    Environment = var.environment
    Project     = "Drone-Telemetry-Pipeline"
  }
}

# 2. S3 Bucket for Raw and Processed Telemetry Data
resource "aws_s3_bucket" "telemetry_bucket" {
  bucket        = var.s3_bucket_name
  force_destroy = true

  tags = {
    Environment = var.environment
    Project     = "Drone-Telemetry-Pipeline"
  }
}

resource "aws_s3_bucket_public_access_block" "block_public" {
  bucket                  = aws_s3_bucket.telemetry_bucket.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# 3. IAM Role for Lambda Function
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

# IAM Policy to allow Lambda to read Kinesis stream, write to S3, and log to CloudWatch
resource "aws_iam_policy" "lambda_policy" {
  name        = "drone-telemetry-lambda-policy"
  description = "Allows Drone Telemetry Lambda to access Kinesis, S3, and CloudWatch"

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
          "s3:PutObjectAcl"
        ]
        Resource = "${aws_s3_bucket.telemetry_bucket.arn}/*"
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

resource "aws_lambda_function" "telemetry_processor" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = "drone-telemetry-processor"
  role             = aws_iam_role.lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  runtime          = "python3.11"
  timeout          = 30

  environment {
    variables = {
      S3_BUCKET = aws_s3_bucket.telemetry_bucket.id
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

# Kinesis Event Source Mapping for Lambda
resource "aws_lambda_event_source_mapping" "kinesis_trigger" {
  event_source_arn  = aws_kinesis_stream.drone_stream.arn
  function_name     = aws_lambda_function.telemetry_processor.function_name
  starting_position = "LATEST"
  batch_size        = 100
}

# 5. AWS IoT Topic Rule to Kinesis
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
    stream_name = aws_kinesis_stream.drone_stream.name
    partition_key = "${$${drone_id}}" # Uses drone_id as the partition key
    role_arn     = aws_iam_role.iot_kinesis_role.arn
  }
}
