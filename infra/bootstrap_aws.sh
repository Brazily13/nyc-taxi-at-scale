#!/usr/bin/env bash
# One-time AWS setup BEFORE Terraform: a private, encrypted, versioned bucket for Terraform state
# and a lock table, then writes infra/terraform/backend.hcl. Safe to re-run.
#   aws login                      # or any other way to get credentials for the project account
#   infra/bootstrap_aws.sh
set -euo pipefail
cd "$(dirname "$0")/.."
REGION="${AWS_REGION:-eu-north-1}"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
BUCKET="nyc-taxi-tfstate-$ACCOUNT"
TABLE="nyc-taxi-tflock"
echo "== account $ACCOUNT, region $REGION"

if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "== creating state bucket s3://$BUCKET"
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
    --create-bucket-configuration "LocationConstraint=$REGION" >/dev/null
fi
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
# Same rule as the Terraform-managed buckets: refuse any request that isn't HTTPS.
aws s3api put-bucket-policy --bucket "$BUCKET" --policy "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Sid\":\"DenyInsecureTransport\",\"Effect\":\"Deny\",\"Principal\":\"*\",\"Action\":\"s3:*\",\"Resource\":[\"arn:aws:s3:::$BUCKET\",\"arn:aws:s3:::$BUCKET/*\"],\"Condition\":{\"Bool\":{\"aws:SecureTransport\":\"false\"}}}]}"

if ! aws dynamodb describe-table --table-name "$TABLE" --region "$REGION" >/dev/null 2>&1; then
  echo "== creating lock table $TABLE"
  aws dynamodb create-table --table-name "$TABLE" --region "$REGION" --billing-mode PAY_PER_REQUEST \
    --attribute-definitions AttributeName=LockID,AttributeType=S \
    --key-schema AttributeName=LockID,KeyType=HASH >/dev/null
fi

cat > infra/terraform/backend.hcl <<HCL
bucket         = "$BUCKET"
region         = "$REGION"
dynamodb_table = "$TABLE"
HCL
echo "== done. Next: cd infra/terraform && terraform init -backend-config=backend.hcl && terraform apply -var-file=prod.tfvars"
