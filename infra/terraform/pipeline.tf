# ------------------------------------------------------------------ Spark on AWS Glue (serverless, pay per second)
# Two jobs, run in order by the pipeline: clean (raw -> curated) then aggregate (curated -> results).
# Amazon EMR needs AWS's paid plan; Glue runs the same PySpark code on the free plan.

data "aws_iam_policy_document" "glue_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["glue.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "glue" {
  name               = "${local.name}-glue-jobs"
  description        = "Spark jobs: read raw, write curated/results, nothing else"
  assume_role_policy = data.aws_iam_policy_document.glue_trust.json
}

# AWS's base role for Glue (job logs, metrics). It grants no access to our data bucket.
resource "aws_iam_role_policy_attachment" "glue_service" {
  role       = aws_iam_role.glue.name
  policy_arn = "arn:${data.aws_partition.this.partition}:iam::aws:policy/service-role/AWSGlueServiceRole"
}

data "aws_iam_policy_document" "glue_data" {
  statement {
    sid       = "ListOurBucket"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.data.arn]
  }
  statement {
    sid       = "ReadInputsAndCode"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/raw/*", "${aws_s3_bucket.data.arn}/code/*", "${aws_s3_bucket.data.arn}/curated/*"]
  }
  statement {
    sid       = "WriteOutputs"
    actions   = ["s3:PutObject", "s3:DeleteObject", "s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/curated/*", "${aws_s3_bucket.data.arn}/results/*", "${aws_s3_bucket.data.arn}/tmp/*"]
  }
  statement {
    sid       = "UseDataKey"
    actions   = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = [aws_kms_key.data.arn]
  }
  statement {
    sid       = "EncryptedJobLogs"
    actions   = ["logs:AssociateKmsKey", "logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:${data.aws_partition.this.partition}:logs:${var.region}:${local.account_id}:log-group:/aws-glue/*"]
  }
}

resource "aws_iam_role_policy" "glue_data" {
  name   = "data-lake-access"
  role   = aws_iam_role.glue.id
  policy = data.aws_iam_policy_document.glue_data.json
}

# Everything a job writes (S3 output, logs) is encrypted with our key.
resource "aws_glue_security_configuration" "tlc" {
  count = local.use_glue ? 1 : 0
  name  = "${local.name}-encrypted"
  encryption_configuration {
    s3_encryption {
      s3_encryption_mode = "SSE-KMS"
      kms_key_arn        = aws_kms_key.data.arn
    }
    cloudwatch_encryption {
      cloudwatch_encryption_mode = "SSE-KMS"
      kms_key_arn                = aws_kms_key.data.arn
    }
    job_bookmarks_encryption {
      job_bookmarks_encryption_mode = "DISABLED"
    }
  }
}

locals {
  use_glue = var.spark_engine == "glue"
  s3       = "s3://${aws_s3_bucket.data.bucket}"
  common_job_args = {
    "--extra-py-files"                   = "${local.s3}/code/tlc_common.py"
    "--TempDir"                          = "${local.s3}/tmp/glue/"
    "--enable-metrics"                   = "true"
    "--enable-observability-metrics"     = "true"
    "--enable-continuous-cloudwatch-log" = "true"
    "--job-bookmark-option"              = "job-bookmark-disable"
  }
  glue_jobs = {
    clean = {
      description = "Raw TLC Parquet -> unified schema + data-quality tag per row -> curated/trips (partitioned)"
      args = {
        "--raw"      = "${local.s3}/raw"
        "--out"      = local.s3
        "--services" = "yellow,green,fhvhv"
        "--years"    = "2019-2026"
      }
    }
    aggregate = {
      description = "curated/trips -> 10 result tables (CSV) in results/"
      args = {
        "--curated" = "${local.s3}/curated/trips"
        "--zones"   = "${local.s3}/raw/taxi_zone_lookup.csv"
        "--out"     = local.s3
      }
    }
  }
}

resource "aws_glue_job" "job" {
  for_each               = local.use_glue ? local.glue_jobs : {}
  name                   = "${local.name}-${each.key}"
  description            = each.value.description
  role_arn               = aws_iam_role.glue.arn
  glue_version           = "5.0" # Spark 3.5, Python 3.11 (same as local tests)
  worker_type            = var.glue_worker_type
  number_of_workers      = var.glue_workers
  timeout                = 180 # minutes: a runaway job can't burn the budget
  max_retries            = 0
  execution_class        = "STANDARD"
  security_configuration = aws_glue_security_configuration.tlc[0].name

  command {
    name            = "glueetl"
    python_version  = "3"
    script_location = "${local.s3}/code/${each.key}.py"
  }

  default_arguments = merge(local.common_job_args, each.value.args)

  execution_property {
    max_concurrent_runs = 1
  }
}

# ------------------------------------------------------------------ alert when a Spark job fails
resource "aws_cloudwatch_event_rule" "glue_failed" {
  count       = local.use_glue ? 1 : 0
  name        = "${local.name}-glue-job-failed"
  description = "A pipeline Spark job failed, timed out or was stopped with an error"
  event_pattern = jsonencode({
    source        = ["aws.glue"]
    "detail-type" = ["Glue Job State Change"]
    detail = {
      jobName = [for j in aws_glue_job.job : j.name]
      state   = ["FAILED", "TIMEOUT", "ERROR"]
    }
  })
}

resource "aws_cloudwatch_event_target" "glue_failed" {
  count = local.use_glue ? 1 : 0
  rule  = aws_cloudwatch_event_rule.glue_failed[0].name
  arn   = aws_sns_topic.alerts.arn
  input_transformer {
    input_paths    = { job = "$.detail.jobName", state = "$.detail.state", run = "$.detail.jobRunId", msg = "$.detail.message" }
    input_template = "\"NYC taxi pipeline: Glue job <job> ended in state <state> (run <run>). <msg>\""
  }
}
