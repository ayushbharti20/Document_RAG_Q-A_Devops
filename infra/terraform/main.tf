data "aws_vpc" "default" {
  default = true
}

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

resource "aws_key_pair" "main" {
  key_name   = "${var.project_name}-key"
  public_key = file(pathexpand(var.public_key_path))
}

# ---------- Security groups ----------
resource "aws_security_group" "monitor" {
  name        = "${var.project_name}-monitor-sg"
  description = "Nagios monitoring server"
  vpc_id      = data.aws_vpc.default.id
  tags        = { Name = "${var.project_name}-monitor-sg" }
}

resource "aws_security_group" "app" {
  name        = "${var.project_name}-app-sg"
  description = "RAG application server"
  vpc_id      = data.aws_vpc.default.id
  tags        = { Name = "${var.project_name}-app-sg" }
}

# Monitor server
resource "aws_vpc_security_group_ingress_rule" "monitor_ssh" {
  security_group_id = aws_security_group.monitor.id
  description       = "SSH from my IP"
  cidr_ipv4         = var.my_ip_cidr
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
}

resource "aws_vpc_security_group_ingress_rule" "monitor_web" {
  security_group_id = aws_security_group.monitor.id
  description       = "Nagios web UI from my IP"
  cidr_ipv4         = var.my_ip_cidr
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

resource "aws_vpc_security_group_egress_rule" "monitor_all" {
  security_group_id = aws_security_group.monitor.id
  description       = "All outbound"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# App server
resource "aws_vpc_security_group_ingress_rule" "app_ssh" {
  security_group_id = aws_security_group.app.id
  description       = "SSH from my IP"
  cidr_ipv4         = var.my_ip_cidr
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
}

resource "aws_vpc_security_group_ingress_rule" "app_http_me" {
  security_group_id = aws_security_group.app.id
  description       = "App port 8000 from my IP"
  cidr_ipv4         = var.my_ip_cidr
  ip_protocol       = "tcp"
  from_port         = 8000
  to_port           = 8000
}

resource "aws_vpc_security_group_ingress_rule" "app_http_monitor" {
  security_group_id            = aws_security_group.app.id
  description                  = "App port 8000 from monitoring server"
  referenced_security_group_id = aws_security_group.monitor.id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_ingress_rule" "app_nrpe" {
  security_group_id            = aws_security_group.app.id
  description                  = "NRPE from monitoring server"
  referenced_security_group_id = aws_security_group.monitor.id
  ip_protocol                  = "tcp"
  from_port                    = 5666
  to_port                      = 5666
}

resource "aws_vpc_security_group_ingress_rule" "app_ping_monitor" {
  security_group_id            = aws_security_group.app.id
  description                  = "ICMP from monitoring server"
  referenced_security_group_id = aws_security_group.monitor.id
  ip_protocol                  = "icmp"
  from_port                    = -1
  to_port                      = -1
}

resource "aws_vpc_security_group_egress_rule" "app_all" {
  security_group_id = aws_security_group.app.id
  description       = "All outbound"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# ---------- Instances ----------
resource "aws_instance" "app" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.app_instance_type
  key_name                    = aws_key_pair.main.key_name
  vpc_security_group_ids      = [aws_security_group.app.id]
  associate_public_ip_address = true

  root_block_device {
    volume_size = var.app_volume_gb
    volume_type = "gp3"
    encrypted   = true
  }

  metadata_options {
    http_tokens = "required"
  }

  lifecycle {
    ignore_changes = [ami, associate_public_ip_address]
  }

  tags = {
    Name = "${var.project_name}-app"
    Role = "app"
  }
}

resource "aws_instance" "monitor" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.monitor_instance_type
  key_name                    = aws_key_pair.main.key_name
  vpc_security_group_ids      = [aws_security_group.monitor.id]
  associate_public_ip_address = true

  root_block_device {
    volume_size = var.monitor_volume_gb
    volume_type = "gp3"
    encrypted   = true
  }

  metadata_options {
    http_tokens = "required"
  }

  lifecycle {
    ignore_changes = [ami, associate_public_ip_address]
  }

  tags = {
    Name = "${var.project_name}-monitor"
    Role = "monitor"
  }
}
