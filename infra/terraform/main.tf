terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}
variable "region" { type = string }
variable "subnet_id" { type = string }
variable "account_id" { type = string }
provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]
}
data "aws_subnet" "demo" { id = var.subnet_id }
data "aws_ssm_parameter" "image" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}
locals {
  bundle = "${path.module}/fieldops.tgz"
  digest = filesha256(local.bundle)
}
resource "aws_s3_bucket" "artifacts" {
  bucket_prefix = "fieldops-demo-"
}
resource "aws_s3_bucket_public_access_block" "private" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_object" "bundle" {
  bucket                 = aws_s3_bucket.artifacts.id
  key                    = "app-${local.digest}.tgz"
  source                 = local.bundle
  source_hash            = local.digest
  server_side_encryption = "AES256"
  depends_on             = [aws_s3_bucket_public_access_block.private]
}
resource "aws_cloudwatch_log_group" "services" {
  name_prefix       = "/fieldops/demo-"
  retention_in_days = 7
}
resource "aws_iam_role" "demo" {
  name_prefix = "fieldops-demo-"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ec2.amazonaws.com" } }]
  })
}
resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.demo.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
resource "aws_iam_role_policy" "app" {
  role = aws_iam_role.demo.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.artifacts.arn}/${aws_s3_object.bundle.key}" },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.services.arn}:*" }
    ]
  })
}
resource "aws_iam_instance_profile" "demo" { role = aws_iam_role.demo.name }
resource "aws_security_group" "demo" {
  name_prefix = "fieldops-demo-"
  vpc_id      = data.aws_subnet.demo.vpc_id
  description = "No inbound ports. Access via SSM port forwarding."
  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
resource "aws_instance" "demo" {
  ami                         = data.aws_ssm_parameter.image.value
  instance_type               = "t3.large"
  subnet_id                   = var.subnet_id
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.demo.id]
  iam_instance_profile        = aws_iam_instance_profile.demo.name
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }
  root_block_device {
    volume_size           = 32
    volume_type           = "gp3"
    encrypted             = true
    delete_on_termination = true
  }
  user_data = templatefile("${path.module}/boot.sh.tftpl", {
    bucket   = aws_s3_bucket.artifacts.id
    key      = aws_s3_object.bundle.key
    checksum = local.digest
    region   = var.region
    group    = aws_cloudwatch_log_group.services.name
  })
  user_data_replace_on_change = true
  tags                        = { Name = "fieldops-disposable-demo" }
  depends_on                  = [aws_iam_role_policy_attachment.ssm, aws_iam_role_policy.app]
}
output "instance_id" { value = aws_instance.demo.id }
output "log_group" { value = aws_cloudwatch_log_group.services.name }
