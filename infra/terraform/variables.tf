variable "region" {
  description = "Home Region of the AWS project (the free plan only allows this one for regional resources)"
  type        = string
  default     = "eu-north-1"
}

variable "alert_email" {
  description = "Email address that receives monitoring alerts and budget warnings (confirm the SNS email once)"
  type        = string
}

variable "github_repo" {
  description = "GitHub repository that deploys, as owner/name (used in names and tags only)"
  type        = string
}

variable "glue_worker_type" {
  description = "Glue worker size: G.1X = 4 vCPU / 16 GB (1 DPU), G.2X = 8 vCPU / 32 GB (2 DPU)"
  type        = string
  default     = "G.1X"
}

variable "glue_workers" {
  description = "Default number of Glue workers per job (the pipeline can override it per run)"
  type        = number
  default     = 10
}

variable "api_data_backend" {
  description = <<-EOT
    Where the API reads the result tables: "s3" (default) reads the published files straight from S3;
    "athena" runs SELECT * through Athena. The account allows only 20 concurrent Athena queries, and
    every new Lambda instance would start some, so S3 is the safer choice under load.
  EOT
  type        = string
  default     = "s3"
  validation {
    condition     = contains(["s3", "athena"], var.api_data_backend)
    error_message = "api_data_backend must be \"s3\" or \"athena\"."
  }
}

variable "api_memory_mb" {
  description = "Lambda memory; CPU grows with memory, so 1024 MB keeps pandas responses fast"
  type        = number
  default     = 1024
}

variable "api_throttle_rps" {
  description = "API Gateway steady-state limit (requests/second); protects the credits from abuse. 200 load-test users send about 165/s, so 300 leaves headroom"
  type        = number
  default     = 300
}

variable "api_throttle_burst" {
  type    = number
  default = 600
}

variable "traffic_alert_per_minute" {
  description = "Requests per minute that trigger the 'traffic spike' alarm (fires during the load test)"
  type        = number
  default     = 600
}

variable "budget_usd" {
  description = "Monthly budget; emails at 50%, 90% and 100% (credits excluded, so real usage is tracked)"
  type        = number
  default     = 20
}

variable "athena_scan_limit_gb" {
  description = "Athena refuses any single query that would scan more than this (cost guard)"
  type        = number
  default     = 25
}
