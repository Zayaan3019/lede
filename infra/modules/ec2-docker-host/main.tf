# A single free-tier-eligible EC2 instance running Docker, deployed to via
# SSM Run Command (no open port 22, no SSH keypair). Meant to be applied and
# destroyed on demand (see the plan's month-5 checkpoint for AI-Evals) —
# destroying this module releases the EIP too, which is the step a manual
# console "stop" skips and the reason EIPs are the most common accidental
# AWS bill.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "name" {
  type = string
}

variable "instance_type" {
  type    = string
  default = "t3.micro" # 1 vCPU / 1GB RAM — free-tier eligible on a new account's credits
}

variable "root_volume_gb" {
  type = number
  # 20 was rejected: RunInstances 400'd with "Volume of size 20GB is smaller
  # than snapshot ... expect size >= 30GB" -- verified empirically, the
  # current AL2023 AMI's root snapshot needs >= 30GB. 30 is also the exact
  # ceiling of AWS's EBS free tier (30GB-months/month for 12 months on a new
  # account), so this stays free without giving any extra headroom back.
  default = 30
}

variable "vpc_id" {
  description = "Leave null to use the account's default VPC"
  type        = string
  default     = null
}

variable "subnet_id" {
  description = "Leave null to use the default VPC's default subnet"
  type        = string
  default     = null
}

variable "app_ports" {
  description = "Ports the app needs open to the internet (e.g. [8000] for the API, [80,443] for a reverse proxy). Port 22 is deliberately never opened."
  type        = list(number)
}

variable "user_data" {
  description = "Cloud-init script — installs Docker/Compose and does first-boot setup"
  type        = string
}

data "aws_vpc" "selected" {
  id      = var.vpc_id
  default = var.vpc_id == null ? true : null
}

# Not every AZ in every account offers every instance type -- verified
# empirically: this account's default subnet resolved to us-east-1e, which
# RunInstances rejected for t3.micro ("not supported in your requested
# Availability Zone"). Filtering subnets to AZs that actually offer the
# instance type is the general fix (account-specific AZ support varies), not
# a fixed exclude-list of AZ names.
data "aws_ec2_instance_type_offerings" "available" {
  filter {
    name   = "instance-type"
    values = [var.instance_type]
  }
  location_type = "availability-zone"
}

data "aws_subnets" "selected" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.selected.id]
  }
  filter {
    name   = "availability-zone"
    values = data.aws_ec2_instance_type_offerings.available.locations
  }
}

# AWS's own pointer to the current standard AL2023 image. A name filter of
# "al2023-ami-*-x86_64" with most_recent also matches the minimal, ECS and
# Neuron variants -- verified the hard way: one host got the Neuron/ECS image,
# and chronicle-host got the minimal image, which ships without the SSM agent
# and so never registered for Run Command.
data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_security_group" "this" {
  name        = "${var.name}-sg"
  # EC2's CreateSecurityGroup rejects non-ASCII characters in GroupDescription
  # -- verified empirically (the em dash below 400'd with "Character sets
  # beyond ASCII are not supported").
  description = "Inbound: only the app ports. No SSH - deploys go through SSM."
  vpc_id      = data.aws_vpc.selected.id
  tags        = { Name = "${var.name}-sg" }

  dynamic "ingress" {
    for_each = var.app_ports
    content {
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_iam_role" "ssm" {
  name = "${var.name}-ssm-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm_core" {
  role       = aws_iam_role.ssm.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "this" {
  name = "${var.name}-instance-profile"
  role = aws_iam_role.ssm.name
}

resource "aws_instance" "this" {
  ami                         = nonsensitive(data.aws_ssm_parameter.al2023.value)
  instance_type               = var.instance_type
  subnet_id                   = coalesce(var.subnet_id, data.aws_subnets.selected.ids[0])
  vpc_security_group_ids      = [aws_security_group.this.id]
  iam_instance_profile        = aws_iam_instance_profile.this.name
  user_data                   = var.user_data
  user_data_replace_on_change = true

  root_block_device {
    volume_size = var.root_volume_gb
    volume_type = "gp3"
  }

  tags = {
    Name    = var.name
    Project = var.name # CI's SSM SendCommand targets by this tag, not a hardcoded instance ID
  }

  # The SSM pointer moves with every Amazon Linux release, so every release
  # changes the AMI id. Without this, a routine `terraform apply` months later
  # plans to REPLACE the instance and destroys the database volumes with it.
  lifecycle {
    ignore_changes = [ami]
  }
}

resource "aws_eip" "this" {
  instance = aws_instance.this.id
  domain   = "vpc"
  tags     = { Name = "${var.name}-eip" }
}

output "instance_id" {
  value = aws_instance.this.id
}

output "public_ip" {
  value = aws_eip.this.public_ip
}

# CloudFront rejects a bare IP address as an origin; it needs a DNS name.
output "public_dns" {
  value = aws_eip.this.public_dns
}

output "security_group_id" {
  value = aws_security_group.this.id
}

output "iam_role_name" {
  value = aws_iam_role.ssm.name
}
