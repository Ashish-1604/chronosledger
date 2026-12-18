# S3 (bronze/) --event--> SQS --trigger--> Lambda
# A message that fails max_receive_count times moves to the dead-letter queue.

resource "aws_sqs_queue" "dlq" {
  name                      = "${var.project}-bronze-events-dlq"
  message_retention_seconds = 1209600 # 14 days to inspect poison messages
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "events" {
  name                       = "${var.project}-bronze-events"
  visibility_timeout_seconds = 200 # must be >= Lambda timeout (180 s)
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

# Only this bucket may send messages to the queue.
data "aws_iam_policy_document" "events_queue" {
  statement {
    sid       = "AllowS3BucketNotifications"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.events.arn]

    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_s3_bucket.lake.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_sqs_queue_policy" "events" {
  queue_url = aws_sqs_queue.events.id
  policy    = data.aws_iam_policy_document.events_queue.json
}

# Every new object under bronze/ publishes an event.
resource "aws_s3_bucket_notification" "bronze" {
  bucket = aws_s3_bucket.lake.id

  queue {
    queue_arn     = aws_sqs_queue.events.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "bronze/"
  }

  depends_on = [aws_sqs_queue_policy.events]
}
