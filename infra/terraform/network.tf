# Private network for Dataproc: VMs get NO public IPs and reach Google APIs
# (Cloud Storage, BigQuery, Logging) through Private Google Access.
resource "google_compute_network" "vpc" {
  name                    = "tlc-vpc"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.apis]
}

resource "google_compute_subnetwork" "dataproc" {
  name                     = "tlc-dataproc-${var.region}"
  ip_cidr_range            = "10.10.0.0/24"
  region                   = var.region
  network                  = google_compute_network.vpc.id
  private_ip_google_access = true
}

# Cluster nodes must talk to each other (HDFS, YARN, Spark shuffle). Nothing else may connect.
resource "google_compute_firewall" "dataproc_internal" {
  name          = "tlc-allow-internal"
  network       = google_compute_network.vpc.id
  source_ranges = [google_compute_subnetwork.dataproc.ip_cidr_range]
  allow { protocol = "tcp" }
  allow { protocol = "udp" }
  allow { protocol = "icmp" }
}

# SSH only through Identity-Aware Proxy (for debugging); never from the open internet.
resource "google_compute_firewall" "iap_ssh" {
  name          = "tlc-allow-iap-ssh"
  network       = google_compute_network.vpc.id
  source_ranges = ["35.235.240.0/20"]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}
