variable "region" {
  description = "AWS region for every resource"
  type        = string
  default     = "ap-south-1"
}

variable "project" {
  description = "Name prefix for all resources"
  type        = string
  default     = "chronosledger"
}

variable "pandas_layer_arn" {
  description = "Official AWS SDK for pandas Lambda layer (pandas + pyarrow + awswrangler) for python3.13 in this region"
  type        = string
  default     = "arn:aws:lambda:ap-south-1:336392948345:layer:AWSSDKPandas-Python313:18"
}

variable "bronze_expiry_days" {
  description = "Raw files in bronze/ are deleted after this many days"
  type        = number
  default     = 30
}

variable "max_receive_count" {
  description = "How many times SQS delivers a message before moving it to the DLQ"
  type        = number
  default     = 2
}
