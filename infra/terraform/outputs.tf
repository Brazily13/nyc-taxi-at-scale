output "app_url" {
  value = "https://${local.app_domain}"
}

output "api_url" {
  value = google_cloud_run_v2_service.api.uri
}

output "hosting_site" {
  value = google_firebase_hosting_site.site.site_id
}

output "bucket" {
  value = google_storage_bucket.data.name
}

output "bq_dataset" {
  value = local.dataset_ref
}

output "image_repo" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}

output "dataproc_service_account" {
  value = google_service_account.dataproc.email
}

output "dataproc_subnet" {
  value = google_compute_subnetwork.dataproc.self_link
}

output "deployer_service_account" {
  value = google_service_account.deployer.email
}

output "workload_identity_provider" {
  value = google_iam_workload_identity_pool_provider.github.name
}

output "github_variables" {
  description = "Paste these into GitHub: Settings -> Secrets and variables -> Actions -> Variables"
  value = {
    GCP_PROJECT_ID  = var.project_id
    GCP_REGION      = var.region
    GCP_BUCKET      = google_storage_bucket.data.name
    WIF_PROVIDER    = google_iam_workload_identity_pool_provider.github.name
    DEPLOYER_SA     = google_service_account.deployer.email
    DATAPROC_SA     = google_service_account.dataproc.email
    DATAPROC_SUBNET = google_compute_subnetwork.dataproc.self_link
    HOSTING_SITE    = google_firebase_hosting_site.site.site_id
  }
}
