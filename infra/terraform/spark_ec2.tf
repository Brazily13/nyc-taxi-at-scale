# ------------------------------------------------------------------ plan B: Spark on a short-lived EC2 instance
# Only when spark_engine = "ec2". Each pipeline run starts ONE instance from this launch template;
# infra/ec2_spark_runner.sh runs the same PySpark jobs in Spark local mode (exactly like the laptop
# run, with more cores and memory), uploads the results and shuts the instance down, which
# terminates it. No SSH, no inbound ports: Session Manager is the only way in, for debugging.

locals {
  use_ec2 = var.spark_engine == "ec2"
}

data "aws_ssm_parameter" "al2023" {
  count = local.use_ec2 ? 1 : 0
  name  = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

data "aws_vpc" "default" {
  count   = local.use_ec2 ? 1 : 0
  default = true
}

data "aws_iam_policy_document" "ec2_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "spark_ec2" {
  count              = local.use_ec2 ? 1 : 0
  name               = "${local.name}-spark-ec2"
  description        = "Plan B Spark instance: read raw, write curated/results, report its status"
  assume_role_policy = data.aws_iam_policy_document.ec2_trust.json
}

data "aws_iam_policy_document" "spark_ec2" {
  statement {
    sid       = "ListOurBucket"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.data.arn]
  }
  statement {
    sid       = "ReadInputsAndCode"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/raw/*", "${aws_s3_bucket.data.arn}/code/*"]
  }
  statement {
    sid       = "ReplaceCuratedPartitions" # sync --delete of the partitions a run rewrites (issue 69)
    actions   = ["s3:DeleteObject"]
    resources = ["${aws_s3_bucket.data.arn}/curated/trips/*"]
  }
  statement {
    sid       = "WriteOutputsAndStatus"
    actions   = ["s3:PutObject", "s3:GetObject", "s3:AbortMultipartUpload"]
    resources = ["${aws_s3_bucket.data.arn}/curated/*", "${aws_s3_bucket.data.arn}/results/*", "${aws_s3_bucket.data.arn}/tmp/*"]
  }
  statement {
    sid       = "UseDataKey"
    actions   = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = [aws_kms_key.data.arn]
  }
  statement {
    sid       = "EmailOnFailure"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }
}

resource "aws_iam_role_policy" "spark_ec2" {
  count  = local.use_ec2 ? 1 : 0
  name   = "data-lake-access"
  role   = aws_iam_role.spark_ec2[0].id
  policy = data.aws_iam_policy_document.spark_ec2.json
}

# Session Manager instead of SSH keys (AWS-managed policy for the SSM agent).
resource "aws_iam_role_policy_attachment" "spark_ssm" {
  count      = local.use_ec2 ? 1 : 0
  role       = aws_iam_role.spark_ec2[0].name
  policy_arn = "arn:${data.aws_partition.this.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "spark_ec2" {
  count = local.use_ec2 ? 1 : 0
  name  = "${local.name}-spark-ec2"
  role  = aws_iam_role.spark_ec2[0].name
}

# Nothing may connect in; the instance only calls out (S3, package mirrors, SNS) over HTTPS.
resource "aws_security_group" "spark_ec2" {
  count       = local.use_ec2 ? 1 : 0
  name        = "${local.name}-spark-ec2"
  description = "Spark run instance: no inbound access"
  vpc_id      = data.aws_vpc.default[0].id
  egress {
    description = "Outbound HTTPS and package downloads"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_launch_template" "spark" {
  count                                = local.use_ec2 ? 1 : 0
  name                                 = "${local.name}-spark"
  description                          = "One pipeline run: Spark local mode, then shuts itself down (terminates)"
  image_id                             = data.aws_ssm_parameter.al2023[0].value
  instance_type                        = var.spark_instance_type
  instance_initiated_shutdown_behavior = "terminate"
  update_default_version               = true

  iam_instance_profile {
    arn = aws_iam_instance_profile.spark_ec2[0].arn
  }

  network_interfaces {
    associate_public_ip_address = true # outbound only (default VPC has no NAT); no inbound rules
    security_groups             = [aws_security_group.spark_ec2[0].id]
    delete_on_termination       = true
  }

  # Room for raw (44 GB) + curated (58 GB) + Spark's spill files; encrypted with our key.
  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size           = 200
      volume_type           = "gp3"
      encrypted             = true
      kms_key_id            = aws_kms_key.data.arn
      delete_on_termination = true
    }
  }

  metadata_options {
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 1
  }

  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "${local.name}-spark-run", role = "spark-run", project = "nyc-taxi-at-scale" }
  }
  tag_specifications {
    resource_type = "volume"
    tags          = { Name = "${local.name}-spark-run", role = "spark-run", project = "nyc-taxi-at-scale" }
  }
}
