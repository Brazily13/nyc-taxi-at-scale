locals {
  app_url = var.enable_cdn ? "https://${aws_cloudfront_distribution.site[0].domain_name}" : aws_apigatewayv2_api.api.api_endpoint
}

output "app_url" {
  description = "Plan A: the CloudFront address. Plan B: the API Gateway address (it serves the site too)"
  value       = local.app_url
}

output "api_url" {
  description = "API Gateway endpoint (the site reaches it as /api/* through CloudFront)"
  value       = aws_apigatewayv2_api.api.api_endpoint
}

output "data_bucket" {
  value = aws_s3_bucket.data.bucket
}

output "web_bucket" {
  value = aws_s3_bucket.web.bucket
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.users.id
}

output "cognito_client_id" {
  value = aws_cognito_user_pool_client.web.id
}

output "ci_user" {
  description = "Create its access key with: aws iam create-access-key --user-name <this>"
  value       = aws_iam_user.ci.name
}

output "github_variables" {
  description = "Paste these into GitHub: Settings -> Secrets and variables -> Actions -> Variables"
  value = {
    AWS_REGION            = var.region
    DATA_BUCKET           = aws_s3_bucket.data.bucket
    WEB_BUCKET            = aws_s3_bucket.web.bucket
    CLOUDFRONT_ID         = var.enable_cdn ? aws_cloudfront_distribution.site[0].id : ""
    APP_URL               = local.app_url
    API_URL               = aws_apigatewayv2_api.api.api_endpoint
    SPARK_ENGINE          = var.spark_engine
    SPARK_LAUNCH_TEMPLATE = local.use_ec2 ? aws_launch_template.spark[0].name : ""
    ALERT_TOPIC_ARN       = aws_sns_topic.alerts.arn
    LAMBDA_FUNCTION       = aws_lambda_function.api.function_name
    COGNITO_USER_POOL_ID  = aws_cognito_user_pool.users.id
    COGNITO_CLIENT_ID     = aws_cognito_user_pool_client.web.id
    GLUE_CLEAN_JOB        = local.use_glue ? aws_glue_job.job["clean"].name : ""
    GLUE_AGGREGATE_JOB    = local.use_glue ? aws_glue_job.job["aggregate"].name : ""
    ATHENA_WORKGROUP      = aws_athena_workgroup.tlc.name
  }
}
