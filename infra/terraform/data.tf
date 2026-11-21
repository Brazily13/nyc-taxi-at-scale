# ------------------------------------------------------------------ encryption at rest (CMEK)
resource "google_kms_key_ring" "tlc" {
  name       = "tlc-keyring"
  location   = var.region
  depends_on = [google_project_service.apis]
}

resource "google_kms_crypto_key" "data" {
  name            = "tlc-data-key"
  key_ring        = google_kms_key_ring.tlc.id
  rotation_period = "7776000s" # 90 days
}

data "google_storage_project_service_account" "gcs" {
  depends_on = [google_project_service.apis]
}

data "google_bigquery_default_service_account" "bq" {
  depends_on = [google_project_service.apis]
}

# Only the Google storage/BigQuery service agents may use the key.
resource "google_kms_crypto_key_iam_member" "gcs_uses_key" {
  crypto_key_id = google_kms_crypto_key.data.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${data.google_storage_project_service_account.gcs.email_address}"
}

resource "google_kms_crypto_key_iam_member" "bq_uses_key" {
  crypto_key_id = google_kms_crypto_key.data.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${data.google_bigquery_default_service_account.bq.email}"
}

# ------------------------------------------------------------------ data lake bucket
resource "google_storage_bucket" "data" {
  name                        = var.data_bucket
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true # student project: easy cleanup

  encryption {
    default_kms_key_name = google_kms_crypto_key.data.id
  }

  # Cost: raw files are rarely read after processing -> cheaper storage class after 30 days.
  lifecycle_rule {
    condition {
      age            = 30
      matches_prefix = ["raw/"]
    }
    action {
      type          = "SetStorageClass"
      storage_class = "NEARLINE"
    }
  }
  lifecycle_rule {
    condition {
      age            = 14
      matches_prefix = ["mr/", "tmp/"]
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_kms_crypto_key_iam_member.gcs_uses_key]
}

# ------------------------------------------------------------------ BigQuery (managed database for the app)
resource "google_bigquery_dataset" "tlc" {
  dataset_id                 = "tlc"
  location                   = var.region
  description                = "NYC taxi result tables loaded from the Spark pipeline"
  delete_contents_on_destroy = true

  default_encryption_configuration {
    kms_key_name = google_kms_crypto_key.data.id
  }

  depends_on = [google_kms_crypto_key_iam_member.bq_uses_key]
}
