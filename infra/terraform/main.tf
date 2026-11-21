# NYC Taxi at Scale: all Google Cloud infrastructure.
#
#   cd infra/terraform
#   terraform init -backend-config="bucket=<PROJECT_ID>-tfstate"
#   terraform apply -var-file=prod.tfvars
#
# See README "Deploy to Google Cloud" for the one-time bootstrap.

terraform {
  required_version = ">= 1.6"
  required_providers {
    google      = { source = "hashicorp/google", version = "~> 6.14" }
    google-beta = { source = "hashicorp/google-beta", version = "~> 6.14" }
  }
  backend "gcs" {
    prefix = "terraform/state"
  }
}

provider "google" {
  project               = var.project_id
  region                = var.region
  user_project_override = true
  billing_project       = var.project_id
}

provider "google-beta" {
  project               = var.project_id
  region                = var.region
  user_project_override = true
  billing_project       = var.project_id
}

data "google_project" "this" {}

locals {
  hosting_site = "${var.project_id}-taxi"
  app_domain   = "${local.hosting_site}.web.app"
  dataset_ref  = "${var.project_id}.${google_bigquery_dataset.tlc.dataset_id}"
}

# ------------------------------------------------------------------ APIs
resource "google_project_service" "apis" {
  for_each = toset([
    "artifactregistry.googleapis.com", "bigquery.googleapis.com", "billingbudgets.googleapis.com",
    "cloudkms.googleapis.com", "cloudresourcemanager.googleapis.com", "compute.googleapis.com",
    "dataproc.googleapis.com", "firebase.googleapis.com", "firebasehosting.googleapis.com",
    "iam.googleapis.com", "iamcredentials.googleapis.com", "identitytoolkit.googleapis.com",
    "logging.googleapis.com", "monitoring.googleapis.com", "run.googleapis.com",
    "serviceusage.googleapis.com", "storage.googleapis.com", "sts.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}
