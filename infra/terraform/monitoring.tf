resource "google_monitoring_notification_channel" "email" {
  display_name = "Team email"
  type         = "email"
  labels       = { email_address = var.alert_email }
  depends_on   = [google_project_service.apis]
}

locals {
  run_filter = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"${google_cloud_run_v2_service.api.name}\""
  channels   = [google_monitoring_notification_channel.email.id]
}

# ------------------------------------------------------------------ uptime check on the public URL
resource "google_monitoring_uptime_check_config" "health" {
  display_name = "Dashboard API health"
  timeout      = "10s"
  period       = "60s"
  http_check {
    path         = "/api/health"
    port         = 443
    use_ssl      = true
    validate_ssl = true
  }
  monitored_resource {
    type   = "uptime_url"
    labels = { project_id = var.project_id, host = local.app_domain }
  }
}

# ------------------------------------------------------------------ alert policies
resource "google_monitoring_alert_policy" "traffic_spike" {
  display_name          = "Traffic spike on dashboard API"
  combiner              = "OR"
  notification_channels = local.channels
  documentation {
    content = "Request rate above ${var.traffic_alert_rps}/s for 1 minute. Expected during load tests; otherwise check for abuse."
  }
  conditions {
    display_name = "Request rate > ${var.traffic_alert_rps}/s"
    condition_threshold {
      filter          = "${local.run_filter} AND metric.type = \"run.googleapis.com/request_count\""
      comparison      = "COMPARISON_GT"
      threshold_value = var.traffic_alert_rps
      duration        = "60s"
      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_RATE"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }
  alert_strategy {
    auto_close = "1800s"
  }
}

resource "google_monitoring_alert_policy" "latency" {
  display_name          = "High API latency (p95)"
  combiner              = "OR"
  notification_channels = local.channels
  conditions {
    display_name = "p95 latency > 1.5 s for 2 min"
    condition_threshold {
      filter          = "${local.run_filter} AND metric.type = \"run.googleapis.com/request_latencies\""
      comparison      = "COMPARISON_GT"
      threshold_value = 1500
      duration        = "120s"
      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_PERCENTILE_95"
        cross_series_reducer = "REDUCE_MAX"
      }
    }
  }
}

resource "google_monitoring_alert_policy" "errors" {
  display_name          = "API server errors (5xx)"
  combiner              = "OR"
  notification_channels = local.channels
  conditions {
    display_name = "5xx rate > 0.1/s for 2 min"
    condition_threshold {
      filter          = "${local.run_filter} AND metric.type = \"run.googleapis.com/request_count\" AND metric.labels.response_code_class = \"5xx\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0.1
      duration        = "120s"
      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_RATE"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }
}

resource "google_monitoring_alert_policy" "uptime" {
  display_name          = "Dashboard is down"
  combiner              = "OR"
  notification_channels = local.channels
  conditions {
    display_name = "Uptime check failing"
    condition_threshold {
      filter          = "metric.type = \"monitoring.googleapis.com/uptime_check/check_passed\" AND metric.labels.check_id = \"${google_monitoring_uptime_check_config.health.uptime_check_id}\" AND resource.type = \"uptime_url\""
      comparison      = "COMPARISON_GT"
      threshold_value = 1
      duration        = "300s"
      aggregations {
        alignment_period     = "1200s"
        per_series_aligner   = "ALIGN_NEXT_OLDER"
        cross_series_reducer = "REDUCE_COUNT_FALSE"
        group_by_fields      = ["resource.label.*"]
      }
    }
  }
}

resource "google_monitoring_alert_policy" "pipeline_failed" {
  display_name          = "Spark pipeline job failed"
  combiner              = "OR"
  notification_channels = local.channels
  conditions {
    display_name = "Dataproc failed jobs > 0"
    condition_threshold {
      filter          = "resource.type = \"cloud_dataproc_cluster\" AND metric.type = \"dataproc.googleapis.com/cluster/job/failed_count\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_SUM"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }
}

resource "google_billing_budget" "budget" {
  count           = var.billing_account_id == "" ? 0 : 1
  billing_account = var.billing_account_id
  display_name    = "NYC taxi project budget"
  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }
  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.budget_usd)
    }
  }
  threshold_rules { threshold_percent = 0.5 }
  threshold_rules { threshold_percent = 0.9 }
  threshold_rules { threshold_percent = 1.0 }
  all_updates_rule {
    monitoring_notification_channels = local.channels
    disable_default_iam_recipients   = false
  }
}

# ------------------------------------------------------------------ operations dashboard
locals {
  svc = google_cloud_run_v2_service.api.name
  # helper: one time-series chart tile
  tile = {
    for k, v in {
      requests  = { title = "Requests per second", metric = "run.googleapis.com/request_count", aligner = "ALIGN_RATE", reducer = "REDUCE_SUM", group = ["metric.label.response_code_class"] }
      latency   = { title = "Latency p95 (ms)", metric = "run.googleapis.com/request_latencies", aligner = "ALIGN_PERCENTILE_95", reducer = "REDUCE_MAX", group = [] }
      instances = { title = "Container instances (auto-scaling)", metric = "run.googleapis.com/container/instance_count", aligner = "ALIGN_MAX", reducer = "REDUCE_SUM", group = ["metric.label.state"] }
      cpu       = { title = "CPU utilisation p95", metric = "run.googleapis.com/container/cpu/utilizations", aligner = "ALIGN_PERCENTILE_95", reducer = "REDUCE_MAX", group = [] }
      memory    = { title = "Memory utilisation p95", metric = "run.googleapis.com/container/memory/utilizations", aligner = "ALIGN_PERCENTILE_95", reducer = "REDUCE_MAX", group = [] }
      } : k => {
      title = v.title
      xyChart = {
        dataSets = [{
          plotType = "LINE"
          timeSeriesQuery = {
            timeSeriesFilter = {
              filter = "resource.type=\"cloud_run_revision\" resource.labels.service_name=\"${local.svc}\" metric.type=\"${v.metric}\""
              aggregation = {
                alignmentPeriod    = "60s"
                perSeriesAligner   = v.aligner
                crossSeriesReducer = v.reducer
                groupByFields      = v.group
              }
            }
          }
        }]
      }
    }
  }
}

resource "google_monitoring_dashboard" "ops" {
  dashboard_json = jsonencode({
    displayName = "NYC Taxi: Operations"
    mosaicLayout = {
      columns = 12
      tiles = [
        { xPos = 0, yPos = 0, width = 6, height = 4, widget = local.tile.requests },
        { xPos = 6, yPos = 0, width = 6, height = 4, widget = local.tile.instances },
        { xPos = 0, yPos = 4, width = 6, height = 4, widget = local.tile.latency },
        { xPos = 6, yPos = 4, width = 3, height = 4, widget = local.tile.cpu },
        { xPos = 9, yPos = 4, width = 3, height = 4, widget = local.tile.memory },
        {
          xPos = 0, yPos = 8, width = 6, height = 4,
          widget = {
            title = "Dataproc jobs failed"
            xyChart = { dataSets = [{ plotType = "STACKED_BAR", timeSeriesQuery = { timeSeriesFilter = {
              filter      = "resource.type=\"cloud_dataproc_cluster\" metric.type=\"dataproc.googleapis.com/cluster/job/failed_count\""
              aggregation = { alignmentPeriod = "300s", perSeriesAligner = "ALIGN_SUM", crossSeriesReducer = "REDUCE_SUM" }
            } } }] }
          }
        },
        {
          xPos = 6, yPos = 8, width = 6, height = 4,
          widget = {
            title      = "Alerts"
            alertChart = { name = google_monitoring_alert_policy.traffic_spike.name }
          }
        },
      ]
    }
  })
}
