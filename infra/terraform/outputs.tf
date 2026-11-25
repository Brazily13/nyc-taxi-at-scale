output "app_url" {
  value = "https://${aws_cloudfront_distribution.site.domain_name}"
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
    AWS_REGION           = var.region
    DATA_BUCKET          = aws_s3_bucket.data.bucket
    WEB_BUCKET           = aws_s3_bucket.web.bucket
    CLOUDFRONT_ID        = aws_cloudfront_distribution.site.id
    APP_URL              = "https://${aws_cloudfront_distribution.site.domain_name}"
    LAMBDA_FUNCTION      = aws_lambda_function.api.function_name
    COGNITO_USER_POOL_ID = aws_cognito_user_pool.users.id
    COGNITO_CLIENT_ID    = aws_cognito_user_pool_client.web.id
    GLUE_CLEAN_JOB       = aws_glue_job.job["clean"].name
    GLUE_AGGREGATE_JOB   = aws_glue_job.job["aggregate"].name
    ATHENA_WORKGROUP     = aws_athena_workgroup.tlc.name
  }
}
