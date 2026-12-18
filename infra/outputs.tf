output "bucket" {
  value = aws_s3_bucket.lake.bucket
}

output "upload_target" {
  description = "Use with: python -m ingestion.upload_batches --target <this>"
  value       = "s3://${aws_s3_bucket.lake.bucket}"
}

output "queue_url" {
  value = aws_sqs_queue.events.url
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.url
}

output "lambda_name" {
  value = aws_lambda_function.processor.function_name
}

output "glue_database" {
  value = aws_glue_catalog_database.lake.name
}

output "athena_workgroup" {
  value = aws_athena_workgroup.lake.name
}
