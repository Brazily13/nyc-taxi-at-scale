# ------------------------------------------------------------------ least-privilege service accounts
# One identity per component. Roles are granted on the specific bucket/dataset wherever GCP allows it.

resource "google_service_account" "dataproc" {
  account_id   = "sa-dataproc"
  display_name = "Dataproc cluster VMs (Spark jobs)"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "api" {
  account_id   = "sa-api"
  display_name = "Cloud Run dashboard API (read-only results)"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "deployer" {
  account_id   = "sa-deployer"
  display_name = "GitHub Actions deployer (keyless via Workload Identity Federation)"
  depends_on   = [google_project_service.apis]
}

# --- Dataproc VMs: run Spark, read/write ONLY our bucket.
resource "google_project_iam_member" "dataproc_worker" {
  project = var.project_id
  role    = "roles/dataproc.worker"
  member  = "serviceAccount:${google_service_account.dataproc.email}"
}

resource "google_storage_bucket_iam_member" "dataproc_bucket" {
  bucket = google_storage_bucket.data.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.dataproc.email}"
}

# --- API: read ONLY the results dataset. No access to the bucket at all.
resource "google_bigquery_dataset_iam_member" "api_reads_results" {
  dataset_id = google_bigquery_dataset.tlc.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.api.email}"
}

resource "google_project_iam_member" "api_runs_queries" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.api.email}"
}

# --- Deployer (CI/CD): deploy the app and run the data pipeline, nothing more.
locals {
  deployer_project_roles = [
    "roles/firebasehosting.admin",             # deploy the static site
    "roles/dataproc.editor",                   # run the pipeline workflow
    "roles/bigquery.jobUser",                  # load results into BigQuery
    "roles/serviceusage.serviceUsageConsumer", # required by firebase-tools
  ]
}

resource "google_project_iam_member" "deployer" {
  for_each = toset(local.deployer_project_roles)
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.deployer.email}"
}

# Deploy new revisions of THIS service only (not every Cloud Run service in the project).
resource "google_cloud_run_v2_service_iam_member" "deployer_deploys_api" {
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.developer"
  member   = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_artifact_registry_repository_iam_member" "deployer_push" {
  location   = google_artifact_registry_repository.images.location
  repository = google_artifact_registry_repository.images.name
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_storage_bucket_iam_member" "deployer_bucket" {
  bucket = google_storage_bucket.data.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_bigquery_dataset_iam_member" "deployer_loads_results" {
  dataset_id = google_bigquery_dataset.tlc.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.deployer.email}"
}

# The deployer may act as the API and Dataproc identities (to attach them), and no others.
resource "google_service_account_iam_member" "deployer_acts_as_api" {
  service_account_id = google_service_account.api.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_service_account_iam_member" "deployer_acts_as_dataproc" {
  service_account_id = google_service_account.dataproc.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.deployer.email}"
}

# ------------------------------------------------------------------ keyless GitHub -> GCP (no JSON keys anywhere)
resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-oidc"
  display_name                       = "GitHub OIDC"
  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }
  # Only workflows from OUR repository's main branch can obtain credentials
  # (a pushed feature branch or a pull request cannot deploy).
  attribute_condition = "assertion.repository == '${var.github_repo}' && assertion.ref == 'refs/heads/main'"
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github_impersonates_deployer" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repo}"
}
