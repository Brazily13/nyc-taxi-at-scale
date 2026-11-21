variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "Region for all regional resources"
  type        = string
  default     = "us-central1"
}

variable "data_bucket" {
  description = "Globally unique name of the data-lake bucket (raw/, curated/, results/, code/)"
  type        = string
}

variable "alert_email" {
  description = "Email address that receives monitoring alerts"
  type        = string
}

variable "github_repo" {
  description = "GitHub repository allowed to deploy, as owner/name"
  type        = string
}

variable "api_image" {
  description = "Initial container image; CI replaces it on every deploy"
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "api_min_instances" {
  description = "0 = scale to zero (cheapest). Set to 1 on demo day to avoid cold starts."
  type        = number
  default     = 0
}

variable "api_max_instances" {
  type    = number
  default = 10
}

variable "api_concurrency" {
  description = "Max concurrent requests per Cloud Run instance; lower = scales out sooner"
  type        = number
  default     = 20
}

variable "traffic_alert_rps" {
  description = "Requests/second that trigger the 'traffic spike' alert (fires during the load test)"
  type        = number
  default     = 10
}

variable "billing_account_id" {
  description = "Billing account ID (XXXXXX-XXXXXX-XXXXXX) for the budget alert; empty = skip budget"
  type        = string
  default     = ""
}

variable "budget_usd" {
  type    = number
  default = 20
}
