# Lede backend host: one EC2 instance running Postgres (pgvector), the API,
# the ingestion worker and Caddy (automatic HTTPS) as Docker containers.
# Deploys go through SSM Run Command (deploy/publish-ec2.sh); no SSH port.
# Secrets are SecureString parameters under /lede/, read by the host at deploy.

terraform {
  required_version = ">= 1.7.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "instance_type" {
  # 2 GB: Postgres ~150 MB, API ~250 MB, worker with the ONNX embedder ~450 MB,
  # Caddy ~30 MB, plus page cache. Swap is added at first boot.
  type    = string
  default = "t3.small"
}

module "host" {
  source        = "./modules/ec2-docker-host"
  name          = "lede-host"
  instance_type = var.instance_type
  app_ports     = [80, 443]
  user_data     = file("${path.module}/user_data.sh")
}

resource "aws_ecr_repository" "backend" {
  name                 = "lede-backend"
  image_tag_mutability = "MUTABLE"
  force_delete         = true
}

resource "aws_ecr_lifecycle_policy" "backend" {
  repository = aws_ecr_repository.backend.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep the last 10 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 10 }
      action       = { type = "expire" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ecr_read" {
  role       = module.host.iam_role_name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
}

data "aws_caller_identity" "current" {}

resource "aws_iam_role_policy" "read_secrets" {
  name = "lede-read-secrets"
  role = module.host.iam_role_name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
      Resource = "arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.current.account_id}:parameter/lede/*"
    }]
  })
}

output "instance_id" {
  value = module.host.instance_id
}

output "ecr_repository" {
  value = aws_ecr_repository.backend.repository_url
}

# sslip.io maps a-b-c-d.sslip.io to a.b.c.d, giving the Elastic IP a stable
# hostname Let's Encrypt will issue a certificate for.
output "api_url" {
  value = "https://${replace(module.host.public_ip, ".", "-")}.sslip.io"
}
