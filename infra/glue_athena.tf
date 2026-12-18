# Glue Data Catalog database: the Lambda registers silver_*, quarantine_* and
# gold tables (with partitions) here through AWS SDK for pandas.
resource "aws_glue_catalog_database" "lake" {
  name = var.project
}

# Athena workgroup with a hard cap on bytes scanned per query (cost guard).
resource "aws_athena_workgroup" "lake" {
  name          = "${var.project}-wg"
  force_destroy = true

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = 1073741824 # 1 GB

    result_configuration {
      output_location = "s3://${aws_s3_bucket.lake.bucket}/athena-results/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}
