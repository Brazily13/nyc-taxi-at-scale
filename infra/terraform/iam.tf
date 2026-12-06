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
  dynamic "statement" {
    for_each = var.enable_cdn ? [1] : []
    content {
      sid       = "RefreshCdn"
      actions   = ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"]
      resources = [aws_cloudfront_distribution.site[0].arn]
    }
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
  dynamic "statement" {
    for_each = local.use_glue ? [1] : []
    content {
      sid       = "RunPipelineJobs"
      actions   = ["glue:StartJobRun", "glue:GetJobRun", "glue:GetJobRuns", "glue:GetJob", "glue:BatchStopJobRun"]
      resources = local.glue_job_arns
    }
  }
  # Plan B: start the Spark instance from OUR launch template only, and watch or stop it.
  dynamic "statement" {
    for_each = local.use_ec2 ? [1] : []
    content {
      sid       = "LaunchSparkInstanceFromTemplate"
      actions   = ["ec2:RunInstances"]
      resources = ["arn:${data.aws_partition.this.partition}:ec2:${var.region}:${local.account_id}:instance/*"]
      condition {
        test     = "ArnLike"
        variable = "ec2:LaunchTemplate"
        values   = [aws_launch_template.spark[0].arn]
      }
    }
  }
  dynamic "statement" {
    for_each = local.use_ec2 ? [1] : []
    content {
      sid     = "LaunchSparkInstanceResources"
      actions = ["ec2:RunInstances"]
      resources = [
        aws_launch_template.spark[0].arn,
        "arn:${data.aws_partition.this.partition}:ec2:${var.region}::image/*",
        "arn:${data.aws_partition.this.partition}:ec2:${var.region}:${local.account_id}:volume/*",
        "arn:${data.aws_partition.this.partition}:ec2:${var.region}:${local.account_id}:network-interface/*",
        "arn:${data.aws_partition.this.partition}:ec2:${var.region}:${local.account_id}:subnet/*",
        "arn:${data.aws_partition.this.partition}:ec2:${var.region}:${local.account_id}:security-group/*",
      ]
    }
  }
  dynamic "statement" {
    for_each = local.use_ec2 ? [1] : []
    content {
      sid       = "TagAtLaunch"
      actions   = ["ec2:CreateTags"]
      resources = ["arn:${data.aws_partition.this.partition}:ec2:${var.region}:${local.account_id}:*/*"]
      condition {
        test     = "StringEquals"
        variable = "ec2:CreateAction"
        values   = ["RunInstances"]
      }
    }
  }
  # The Spark instance's disk is encrypted with our key: EC2 needs a grant made for the launch.
  dynamic "statement" {
    for_each = local.use_ec2 ? [1] : []
    content {
      sid       = "EncryptedSparkDisk"
      actions   = ["kms:CreateGrant"]
      resources = [aws_kms_key.data.arn]
      condition {
        test     = "Bool"
        variable = "kms:GrantIsForAWSResource"
        values   = ["true"]
      }
    }
  }
  dynamic "statement" {
    for_each = local.use_ec2 ? [1] : []
    content {
      sid       = "PassSparkRole"
      actions   = ["iam:PassRole"]
      resources = [aws_iam_role.spark_ec2[0].arn]
    }
  }
  dynamic "statement" {
    for_each = local.use_ec2 ? [1] : []
    content {
      sid       = "WatchAndStopSparkInstances"
      actions   = ["ec2:DescribeInstances", "ec2:DescribeInstanceStatus"]
      resources = ["*"]
    }
  }
  dynamic "statement" {
    for_each = local.use_ec2 ? [1] : []
    content {
      sid       = "StopOnlyOurSparkInstances"
      actions   = ["ec2:TerminateInstances"]
      resources = ["arn:${data.aws_partition.this.partition}:ec2:${var.region}:${local.account_id}:instance/*"]
      condition {
        test     = "StringEquals"
        variable = "aws:ResourceTag/role"
        values   = ["spark-run"]
      }
    }
  }
  dynamic "statement" {
    for_each = local.use_ec2 ? [1] : []
    content {
      sid       = "ReadRunStatus"
      actions   = ["s3:GetObject"]
      resources = ["${aws_s3_bucket.data.arn}/tmp/ec2-runs/*"]
    }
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

# A managed policy (6,144-character limit) rather than an inline one (2,048 for users).
resource "aws_iam_policy" "ci" {
  name        = "${local.name}-ci-deploy-and-run-pipeline"
  description = "GitHub Actions: deploy the app and run the data pipeline, nothing else"
  policy      = data.aws_iam_policy_document.ci.json
}

resource "aws_iam_user_policy_attachment" "ci" {
  user       = aws_iam_user.ci.name
  policy_arn = aws_iam_policy.ci.arn
}
