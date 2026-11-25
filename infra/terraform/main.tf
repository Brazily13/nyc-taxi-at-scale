# NYC Taxi at Scale: all AWS infrastructure.
#
#   infra/bootstrap_aws.sh                      # once: state bucket + lock table, writes backend.hcl
#   cd infra/terraform
#   terraform init -backend-config=backend.hcl
#   terraform apply -var-file=prod.tfvars
#
# The account uses AWS's free plan ("Sign up for AWS (new)"), whose service control policies allow
# regional resources only in the project's home Region (eu-north-1 for Egypt). Global services
# (CloudFront, IAM, Budgets) are reached through us-east-1. See README "Deploy to AWS".

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.7" }
  }
  backend "s3" {
    key     = "terraform/state.tfstate"
    encrypt = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "nyc-taxi-at-scale", managed-by = "terraform" }
  }
}

data "aws_caller_identity" "me" {}
data "aws_partition" "this" {}

locals {
  account_id = data.aws_caller_identity.me.account_id
  name       = "nyc-taxi"
  # Bucket names are global: add the account ID so they never clash with anyone else's.
  data_bucket = "${local.name}-data-${local.account_id}"
  web_bucket  = "${local.name}-web-${local.account_id}"
}
