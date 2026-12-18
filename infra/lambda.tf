# Package only the code the Lambda needs: transform/ and gold/.
# pandas, pyarrow and awswrangler come from the official AWS SDK for pandas layer.
data "archive_file" "processor" {
  type        = "zip"
  source_dir  = "${path.module}/.."
  output_path = "${path.module}/build/processor.zip"
  excludes = [
    ".git/**", ".gitignore", ".pytest_cache/**", "**/__pycache__/**",
    "data/**", "lake/**", "infra/**", "ingestion/**", "sql/**", "tests/**",
    "README.md", "requirements.txt", "pytest.ini", "*.md", "**/*.md",
  ]
}

resource "aws_cloudwatch_log_group" "processor" {
  name              = "/aws/lambda/${var.project}-processor"
  retention_in_days = 7 # keep logs cheap
}

resource "aws_lambda_function" "processor" {
  function_name    = "${var.project}-processor"
  role             = aws_iam_role.processor.arn
  runtime          = "python3.13"
  handler          = "transform.handler.lambda_handler"
  filename         = data.archive_file.processor.output_path
  source_code_hash = data.archive_file.processor.output_base64sha256
  layers           = [var.pandas_layer_arn]
  memory_size      = 1536
  timeout          = 180

  environment {
    variables = {
      LAKE_ROOT     = "s3://${aws_s3_bucket.lake.bucket}"
      GLUE_DATABASE = aws_glue_catalog_database.lake.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.processor, aws_iam_role_policy.processor]
}

# SQS -> Lambda. Collect up to 10 files / 15 s so one batch upload is usually
# handled in one call; report failures per message so one poison file does not
# send the whole batch to the DLQ.
resource "aws_lambda_event_source_mapping" "events" {
  event_source_arn                   = aws_sqs_queue.events.arn
  function_name                      = aws_lambda_function.processor.arn
  batch_size                         = 10
  maximum_batching_window_in_seconds = 15
  function_response_types            = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 2 # keeps silver writes mostly sequential
  }
}
