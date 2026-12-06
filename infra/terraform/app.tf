# ------------------------------------------------------------------ login: Amazon Cognito user pool
resource "aws_cognito_user_pool" "users" {
  name                     = "${local.name}-users"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"] # new accounts confirm their email with a 6-digit code
  deletion_protection      = "INACTIVE"
  user_pool_tier           = "ESSENTIALS"

  # Length over composition rules (NIST SP 800-63B): at least 8 characters, any characters.
  password_policy {
    minimum_length                   = 8
    require_lowercase                = false
    require_uppercase                = false
    require_numbers                  = false
    require_symbols                  = false
    temporary_password_validity_days = 3
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  verification_message_template {
    default_email_option = "CONFIRM_WITH_CODE"
    email_subject        = "Your NYC Taxi at Scale verification code"
    email_message        = "Your verification code is {####}. It expires in 24 hours."
  }

  email_configuration {
    email_sending_account = "COGNITO_DEFAULT"
  }
}

resource "aws_cognito_user_pool_client" "web" {
  name                          = "web"
  user_pool_id                  = aws_cognito_user_pool.users.id
  generate_secret               = false # browser app: a secret couldn't be kept secret
  explicit_auth_flows           = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED" # same error for unknown email and wrong password
  enable_token_revocation       = true
  id_token_validity             = 60
  access_token_validity         = 60
  refresh_token_validity        = 1
  token_validity_units {
    id_token      = "minutes"
    access_token  = "minutes"
    refresh_token = "days"
  }
  read_attributes  = ["email", "email_verified"]
  write_attributes = ["email"]
}

# ------------------------------------------------------------------ API: AWS Lambda (serverless, auto-scaling)
data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api" {
  name               = "${local.name}-api"
  description        = "Dashboard API: read the published result tables, nothing else"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

locals {
  api_uses_athena = var.api_data_backend == "athena"
}

data "aws_iam_policy_document" "api" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api_lambda.arn}:*"]
  }
  # Result tables only. raw/ and curated/ (the full trip records) are NOT readable by the API.
  statement {
    sid       = "ReadResultTables"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/tables/*"]
  }
  # Decrypt only: the API never writes anything (Athena mode also writes encrypted query results).
  statement {
    sid       = "UseDataKey"
    actions   = local.api_uses_athena ? ["kms:Decrypt", "kms:GenerateDataKey"] : ["kms:Decrypt"]
    resources = [aws_kms_key.data.arn]
  }
  # Only when the API queries through Athena (api_data_backend = "athena").
  dynamic "statement" {
    for_each = local.api_uses_athena ? [1] : []
    content {
      sid       = "RunQueriesInOurWorkgroup"
      actions   = ["athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults", "athena:StopQueryExecution"]
      resources = [aws_athena_workgroup.tlc.arn]
    }
  }
  dynamic "statement" {
    for_each = local.api_uses_athena ? [1] : []
    content {
      sid     = "ReadTableDefinitions"
      actions = ["glue:GetDatabase", "glue:GetTable", "glue:GetTables", "glue:GetPartition", "glue:GetPartitions"]
      resources = [
        "arn:${data.aws_partition.this.partition}:glue:${var.region}:${local.account_id}:catalog",
        "arn:${data.aws_partition.this.partition}:glue:${var.region}:${local.account_id}:database/${aws_glue_catalog_database.tlc.name}",
        "arn:${data.aws_partition.this.partition}:glue:${var.region}:${local.account_id}:table/${aws_glue_catalog_database.tlc.name}/*",
      ]
    }
  }
  dynamic "statement" {
    for_each = local.api_uses_athena ? [1] : []
    content {
      sid       = "ListOnlyTablesAndQueryResults"
      actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
      resources = [aws_s3_bucket.data.arn]
      condition {
        test     = "StringLike"
        variable = "s3:prefix"
        values   = ["tables/*", "athena-results/*"]
      }
    }
  }
  dynamic "statement" {
    for_each = local.api_uses_athena ? [1] : []
    content {
      sid       = "QueryResultFiles"
      actions   = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
      resources = ["${aws_s3_bucket.data.arn}/athena-results/*"]
    }
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "read-results"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_cloudwatch_log_group" "api_lambda" {
  name              = "/aws/lambda/${local.name}-api"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.data.arn
}

# Terraform creates the function with a placeholder; CI (deploy.yml) uploads the real code.
data "archive_file" "placeholder" {
  type        = "zip"
  output_path = "${path.module}/.build/placeholder.zip"
  source {
    filename = "api/lambda_handler.py"
    content  = "def handler(event, context):\n    return {'statusCode': 503, 'body': 'API not deployed yet: run the Deploy workflow'}\n"
  }
}

resource "aws_lambda_function" "api" {
  function_name    = "${local.name}-api"
  description      = "FastAPI dashboard API (Mangum adapter)"
  role             = aws_iam_role.api.arn
  runtime          = "python3.12"
  architectures    = ["x86_64"]
  handler          = "api.lambda_handler.handler"
  filename         = data.archive_file.placeholder.output_path
  source_code_hash = data.archive_file.placeholder.output_base64sha256
  memory_size      = var.api_memory_mb
  timeout          = 29 # API Gateway gives up at 30 s

  environment {
    variables = {
      DATA_BACKEND         = var.api_data_backend
      DATA_BUCKET          = aws_s3_bucket.data.bucket
      ATHENA_WORKGROUP     = aws_athena_workgroup.tlc.name
      ATHENA_DATABASE      = aws_glue_catalog_database.tlc.name
      COGNITO_REGION       = var.region
      COGNITO_USER_POOL_ID = aws_cognito_user_pool.users.id
      COGNITO_CLIENT_ID    = aws_cognito_user_pool_client.web.id
      CACHE_TTL_SECONDS    = "3600"                     # results only change when the pipeline runs
      SERVE_STATIC         = var.enable_cdn ? "0" : "1" # plan B: the Lambda serves the site too
    }
  }

  # CI/CD deploys new code; Terraform owns everything else.
  lifecycle {
    ignore_changes = [filename, source_code_hash, s3_bucket, s3_key, s3_object_version]
  }
  depends_on = [aws_cloudwatch_log_group.api_lambda, aws_iam_role_policy.api]
}

# ------------------------------------------------------------------ Amazon API Gateway (HTTP API) in front of Lambda
resource "aws_apigatewayv2_api" "api" {
  name          = "${local.name}-api"
  protocol_type = "HTTP"
  description   = "Dashboard API; data routes require a Cognito login token"
}

# First gate: API Gateway checks the Cognito token before Lambda even runs (the API checks it again).
resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.api.id
  name             = "cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    issuer   = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.users.id}"
    audience = [aws_cognito_user_pool_client.web.id]
  }
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 29000
}

resource "aws_apigatewayv2_route" "health" {
  api_id    = aws_apigatewayv2_api.api.id
  route_key = "GET /api/health" # public: the deploy smoke test and quick manual checks
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_apigatewayv2_route" "data" {
  api_id             = aws_apigatewayv2_api.api.id
  route_key          = "GET /api/{proxy+}"
  target             = "integrations/${aws_apigatewayv2_integration.lambda.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito.id
}

# Plan B (no CloudFront): the site's pages and files come from the same Lambda, without login.
resource "aws_apigatewayv2_route" "site" {
  for_each  = var.enable_cdn ? toset([]) : toset(["GET /", "GET /{proxy+}"])
  api_id    = aws_apigatewayv2_api.api.id
  route_key = each.value
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_cloudwatch_log_group" "api_access" {
  name              = "/aws/apigateway/${local.name}-api"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.data.arn
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_rate_limit  = var.api_throttle_rps
    throttling_burst_limit = var.api_throttle_burst
  }
  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api_access.arn
    format = jsonencode({
      requestId     = "$context.requestId", ip = "$context.identity.sourceIp", method = "$context.httpMethod",
      path          = "$context.path", status = "$context.status", latencyMs = "$context.responseLatency",
      integrationMs = "$context.integrationLatency", authError = "$context.authorizer.error"
    })
  }
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*"
}

# ------------------------------------------------------------------ front end: private S3 bucket + CloudFront CDN
resource "aws_s3_bucket" "web" {
  bucket        = local.web_bucket
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "web" {
  bucket                  = aws_s3_bucket.web.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "web" {
  bucket = aws_s3_bucket.web.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "web" {
  bucket = aws_s3_bucket.web.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256" # public site files: S3-managed keys are enough
    }
  }
}

resource "aws_cloudfront_origin_access_control" "web" {
  name                              = "${local.name}-web"
  description                       = "CloudFront signs every request to the private site bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# Only this CloudFront distribution may read the site bucket; the bucket itself stays private.
data "aws_iam_policy_document" "web_bucket" {
  dynamic "statement" {
    for_each = var.enable_cdn ? [1] : []
    content {
      sid       = "CloudFrontReadsSite"
      actions   = ["s3:GetObject"]
      resources = ["${aws_s3_bucket.web.arn}/*"]
      principals {
        type        = "Service"
        identifiers = ["cloudfront.amazonaws.com"]
      }
      condition {
        test     = "StringEquals"
        variable = "AWS:SourceArn"
        values   = [aws_cloudfront_distribution.site[0].arn]
      }
    }
  }
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.web.arn, "${aws_s3_bucket.web.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "web" {
  bucket     = aws_s3_bucket.web.id
  policy     = data.aws_iam_policy_document.web_bucket.json
  depends_on = [aws_s3_bucket_public_access_block.web]
}

# Same security headers the API sets, plus the page's Content-Security-Policy.
resource "aws_cloudfront_response_headers_policy" "security" {
  name = "${local.name}-security-headers"
  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = true
      override                   = true
    }
    content_type_options {
      override = true
    }
    frame_options {
      frame_option = "DENY"
      override     = true
    }
    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }
    content_security_policy {
      override = true
      content_security_policy = join("; ", [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        "img-src 'self' data: blob:",
        "connect-src 'self' https://cognito-idp.${var.region}.amazonaws.com",
        "frame-ancestors 'none'",
      ])
    }
  }
}

data "aws_cloudfront_cache_policy" "optimized" {
  name = "Managed-CachingOptimized"
}

data "aws_cloudfront_origin_request_policy" "all_but_host" {
  name = "Managed-AllViewerExceptHostHeader"
}

# API responses: the login token is part of the cache key, and the API answers "private",
# so one user's data is never served to another. TTL 0 = always ask the API.
resource "aws_cloudfront_cache_policy" "api" {
  name        = "${local.name}-api-per-user"
  min_ttl     = 0
  default_ttl = 0
  max_ttl     = 1
  parameters_in_cache_key_and_forwarded_to_origin {
    headers_config {
      header_behavior = "whitelist"
      headers {
        items = ["Authorization"]
      }
    }
    query_strings_config {
      query_string_behavior = "all"
    }
    cookies_config {
      cookie_behavior = "none"
    }
    enable_accept_encoding_gzip   = true
    enable_accept_encoding_brotli = true
  }
}

locals {
  api_origin_domain = replace(aws_apigatewayv2_api.api.api_endpoint, "https://", "")
}

resource "aws_cloudfront_distribution" "site" {
  count               = var.enable_cdn ? 1 : 0
  enabled             = true
  comment             = "NYC Taxi at Scale dashboard"
  default_root_object = "index.html"
  price_class         = "PriceClass_100" # North America + Europe edges: cheapest
  http_version        = "http2and3"

  origin {
    origin_id                = "site"
    domain_name              = aws_s3_bucket.web.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.web.id
  }

  origin {
    origin_id   = "api"
    domain_name = local.api_origin_domain
    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  default_cache_behavior {
    target_origin_id           = "site"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
  }

  ordered_cache_behavior {
    path_pattern               = "/api/*"
    target_origin_id           = "api"
    viewer_protocol_policy     = "https-only"
    allowed_methods            = ["GET", "HEAD", "OPTIONS"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = aws_cloudfront_cache_policy.api.id
    origin_request_policy_id   = data.aws_cloudfront_origin_request_policy.all_but_host.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true # https://<id>.cloudfront.net with AWS's TLS certificate
  }
}
