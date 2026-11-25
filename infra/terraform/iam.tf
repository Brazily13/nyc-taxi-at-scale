# ------------------------------------------------------------------ CI/CD identity (GitHub Actions)
# The free plan's service control policy denies iam:*Provider*, so GitHub's keyless OIDC login is
# not possible on this account. Instead GitHub Actions uses ONE IAM user whose access key is stored
# as an encrypted GitHub secret. It can deploy code and run the pipeline, nothing else: it cannot
# change IAM, KMS, networking or any Terraform-managed setting (Terraform is applied by the project
# lead). Create the key with the CLI (README), so it never appears in Terraform state; rotate or
# delete it after the demo.

resource "aws_iam_user" "ci" {
  name = "${local.name}-ci"
  path = "/ci/"
}

locals {
  glue_job_arns = [for j in aws_glue_job.job : j.arn]
  catalog_arns = [
    "arn:${data.aws_partition.this.partition}:glue:${var.region}:${local.account_id}:catalog",
    "arn:${data.aws_partition.this.partition}:glue:${var.region}:${local.account_id}:database/${aws_glue_catalog_database.tlc.name}",
    "arn:${data.aws_partition.this.partition}:glue:${var.region}:${local.account_id}:table/${aws_glue_catalog_database.tlc.name}/*",
  ]
}

data "aws_iam_policy_document" "ci" {
  # --- deploy.yml: new API code + front end
  statement {
    sid       = "UpdateApiCodeOnly"
    actions   = ["lambda:UpdateFunctionCode", "lambda:GetFunction", "lambda:GetFunctionConfiguration"]
    resources = [aws_lambda_function.api.arn]
  }
  statement {
    sid       = "PublishSite"
    actions   = ["s3:ListBucket", "s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = [aws_s3_bucket.web.arn, "${aws_s3_bucket.web.arn}/*"]
  }
  statement {
    sid       = "RefreshCdn"
    actions   = ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"]
    resources = [aws_cloudfront_distribution.site.arn]
  }
  # --- ingest.yml + pipeline.yml: data lake (the CI user can't delete raw or curated data)
  statement {
    sid       = "ListDataLake"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.data.arn]
  }
  statement {
    sid     = "WriteInputsAndCode"
    actions = ["s3:PutObject", "s3:GetObject"]
    resources = [
      "${aws_s3_bucket.data.arn}/raw/*",
      "${aws_s3_bucket.data.arn}/code/*",
    ]
  }
  statement {
    sid       = "ReadResultsAndCuratedForValidation"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/results/*", "${aws_s3_bucket.data.arn}/curated/*"]
  }
  statement {
    sid     = "PublishTablesAndQuery"
    actions = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"]
    resources = [
      "${aws_s3_bucket.data.arn}/tables/*",
      "${aws_s3_bucket.data.arn}/athena-results/*",
    ]
  }
  statement {
    sid       = "UseDataKey"
    actions   = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = [aws_kms_key.data.arn]
  }
  statement {
    sid       = "RunPipelineJobs"
    actions   = ["glue:StartJobRun", "glue:GetJobRun", "glue:GetJobRuns", "glue:GetJob", "glue:BatchStopJobRun"]
    resources = local.glue_job_arns
  }
  statement {
    sid = "ManageResultTables"
    actions = ["glue:GetDatabase", "glue:GetTable", "glue:GetTables", "glue:CreateTable", "glue:UpdateTable",
    "glue:DeleteTable", "glue:GetPartition", "glue:GetPartitions", "glue:BatchCreatePartition", "glue:CreatePartition"]
    resources = local.catalog_arns
  }
  statement {
    sid       = "RunValidationQueries"
    actions   = ["athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults", "athena:StopQueryExecution"]
    resources = [aws_athena_workgroup.tlc.arn]
  }
}

resource "aws_iam_user_policy" "ci" {
  name   = "deploy-and-run-pipeline"
  user   = aws_iam_user.ci.name
  policy = data.aws_iam_policy_document.ci.json
}
