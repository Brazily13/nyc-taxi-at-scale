# ------------------------------------------------------------------ alert channel: encrypted SNS topic -> team email
resource "aws_sns_topic" "alerts" {
  name              = "${local.name}-alerts"
  kms_master_key_id = aws_kms_key.data.arn
}

data "aws_iam_policy_document" "alerts" {
  statement {
    sid       = "AlarmsAndEventsMayPublish"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com", "events.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.alerts.json
}

# AWS emails a confirmation link once; alerts arrive only after it is clicked.
resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  api_dims    = { ApiId = aws_apigatewayv2_api.api.id, Stage = "$default" }
  lambda_dims = { FunctionName = aws_lambda_function.api.function_name }
  alarm_to    = [aws_sns_topic.alerts.arn]
}

# ------------------------------------------------------------------ alarms
resource "aws_cloudwatch_metric_alarm" "traffic_spike" {
  alarm_name          = "${local.name}-traffic-spike"
  alarm_description   = "More than ${var.traffic_alert_per_minute} API requests per minute. Expected during load tests; otherwise check for abuse."
  namespace           = "AWS/ApiGateway"
  metric_name         = "Count"
  dimensions          = local.api_dims
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 1
  threshold           = var.traffic_alert_per_minute
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_to
  ok_actions          = local.alarm_to
}

resource "aws_cloudwatch_metric_alarm" "latency" {
  alarm_name          = "${local.name}-high-latency-p95"
  alarm_description   = "API p95 latency above 1.5 s for 2 minutes."
  namespace           = "AWS/ApiGateway"
  metric_name         = "Latency"
  dimensions          = local.api_dims
  extended_statistic  = "p95"
  period              = 60
  evaluation_periods  = 2
  threshold           = 1500
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_to
}

resource "aws_cloudwatch_metric_alarm" "server_errors" {
  alarm_name          = "${local.name}-server-errors"
  alarm_description   = "API answered with 5xx errors in 2 consecutive minutes."
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  dimensions          = local.api_dims
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 2
  threshold           = 5
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_to
}

resource "aws_cloudwatch_metric_alarm" "lambda_throttles" {
  alarm_name          = "${local.name}-lambda-throttled"
  alarm_description   = "Lambda hit its concurrency limit: requests were rejected (raise the account quota)."
  namespace           = "AWS/Lambda"
  metric_name         = "Throttles"
  dimensions          = local.lambda_dims
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_to
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "${local.name}-lambda-errors"
  alarm_description   = "The API function crashed or timed out."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = local.lambda_dims
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_to
}

# ------------------------------------------------------------------ budget ($20, real usage before credits)
resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_types {
    include_credit = false # the free-plan credits would hide real usage
    include_refund = false
  }

  dynamic "notification" {
    for_each = [50, 90, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}

# ------------------------------------------------------------------ operations dashboard
locals {
  api_id = aws_apigatewayv2_api.api.id
  fn     = aws_lambda_function.api.function_name
  metric_widget = {
    requests = {
      title = "API requests per minute (by result)"
      metrics = [["AWS/ApiGateway", "Count", "ApiId", local.api_id, "Stage", "$default", { stat = "Sum", label = "all" }],
        [".", "4xx", ".", ".", ".", ".", { stat = "Sum", label = "4xx (e.g. no login)" }],
      [".", "5xx", ".", ".", ".", ".", { stat = "Sum", label = "5xx" }]]
    }
    latency = {
      title = "API latency (ms)"
      metrics = [["AWS/ApiGateway", "Latency", "ApiId", local.api_id, "Stage", "$default", { stat = "p50", label = "p50" }],
        ["...", { stat = "p95", label = "p95" }],
      ["...", { stat = "p99", label = "p99" }]]
    }
    concurrency = {
      title = "Lambda instances running at once (auto-scaling)"
      metrics = [["AWS/Lambda", "ConcurrentExecutions", "FunctionName", local.fn, { stat = "Maximum", label = "concurrent executions" }],
      [".", "Throttles", ".", ".", { stat = "Sum", label = "throttled" }]]
    }
    duration = {
      title = "Lambda duration (ms) and cold starts"
      metrics = [["AWS/Lambda", "Duration", "FunctionName", local.fn, { stat = "p95", label = "p95 duration" }],
      [".", "Invocations", ".", ".", { stat = "Sum", label = "invocations", yAxis = "right" }]]
    }
    # Plan A shows the Glue jobs, plan B the Spark instance's CPU (chosen as JSON text: the two differ in shape).
    glue = jsondecode(local.use_glue ? jsonencode({
      title   = "Spark pipeline (Glue): run time"
      metrics = [for j in aws_glue_job.job : ["Glue", "glue.driver.aggregate.elapsedTime", "JobName", j.name, "JobRunId", "ALL", "Type", "count", { stat = "Maximum", label = "${j.name} elapsed (ms)" }]]
      }) : jsonencode({
      title   = "Spark pipeline (EC2 instance): CPU use"
      metrics = [[{ expression = "SEARCH('{AWS/EC2,InstanceId} MetricName=\"CPUUtilization\"', 'Average', 60)", id = "cpu", label = "CPU %" }]]
    }))
    athena = {
      title   = "Athena: data scanned per query (bytes)"
      metrics = [["AWS/Athena", "ProcessedBytes", "WorkGroup", aws_athena_workgroup.tlc.name, "QueryState", "SUCCEEDED", "QueryType", "DML", { stat = "Sum" }]]
    }
  }
}

resource "aws_cloudwatch_dashboard" "ops" {
  dashboard_name = "${local.name}-operations"
  dashboard_body = jsonencode({
    widgets = concat(
      [for i, k in ["requests", "concurrency", "latency", "duration", "glue", "athena"] : {
        type   = "metric"
        x      = (i % 2) * 12
        y      = floor(i / 2) * 6
        width  = 12
        height = 6
        properties = {
          title   = local.metric_widget[k].title
          metrics = local.metric_widget[k].metrics
          region  = var.region
          period  = 60
          view    = "timeSeries"
          stacked = false
        }
      }],
      [{
        type   = "alarm"
        x      = 0
        y      = 18
        width  = 24
        height = 3
        properties = {
          title = "Alarms"
          alarms = [aws_cloudwatch_metric_alarm.traffic_spike.arn, aws_cloudwatch_metric_alarm.latency.arn,
            aws_cloudwatch_metric_alarm.server_errors.arn, aws_cloudwatch_metric_alarm.lambda_throttles.arn,
          aws_cloudwatch_metric_alarm.lambda_errors.arn]
        }
      }]
    )
  })
}
