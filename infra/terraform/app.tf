# ------------------------------------------------------------------ container registry
resource "google_artifact_registry_repository" "images" {
  repository_id = "nyc-taxi"
  location      = var.region
  format        = "DOCKER"
  description   = "Dashboard API images"
  cleanup_policies {
    id     = "keep-last-10"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }
  depends_on = [google_project_service.apis]
}

# ------------------------------------------------------------------ Cloud Run API (serverless, auto-scaling)
resource "google_cloud_run_v2_service" "api" {
  name                = "nyc-taxi-api"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    service_account                  = google_service_account.api.email
    max_instance_request_concurrency = var.api_concurrency
    timeout                          = "30s"

    scaling {
      min_instance_count = var.api_min_instances
      max_instance_count = var.api_max_instances
    }

    containers {
      image = var.api_image
      resources {
        limits = { cpu = "1", memory = "512Mi" }
      }
      env {
        name  = "DATA_BACKEND"
        value = "bigquery"
      }
      env {
        name  = "BQ_DATASET"
        value = local.dataset_ref
      }
      env {
        name  = "FIREBASE_PROJECT_ID"
        value = var.project_id
      }
      startup_probe {
        http_get {
          path = "/api/health"
        }
      }
    }
  }

  # CI/CD deploys new images; Terraform owns everything else.
  lifecycle {
    ignore_changes = [template[0].containers[0].image, client, client_version]
  }
  depends_on = [google_project_service.apis]
}

# The API is reachable publicly over HTTPS, but every data endpoint checks the user's login token.
resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ------------------------------------------------------------------ Firebase: hosting (CDN) + authentication
resource "google_firebase_project" "this" {
  provider   = google-beta
  project    = var.project_id
  depends_on = [google_project_service.apis]
}

resource "google_firebase_web_app" "web" {
  provider     = google-beta
  project      = var.project_id
  display_name = "NYC Taxi at Scale"
  depends_on   = [google_firebase_project.this]
}

resource "google_firebase_hosting_site" "site" {
  provider = google-beta
  project  = var.project_id
  site_id  = local.hosting_site
  app_id   = google_firebase_web_app.web.app_id
}

resource "google_identity_platform_config" "auth" {
  project = var.project_id
  sign_in {
    allow_duplicate_emails = false
    email {
      enabled           = true
      password_required = true
    }
  }
  authorized_domains = [
    "localhost",
    local.app_domain,
    "${local.hosting_site}.firebaseapp.com",
  ]
  depends_on = [google_firebase_project.this]
}
