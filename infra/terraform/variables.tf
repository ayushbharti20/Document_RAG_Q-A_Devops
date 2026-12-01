variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "ap-southeast-2"
}

variable "aws_profile" {
  description = "AWS CLI profile used by Terraform"
  type        = string
  default     = "project-rag"
}

variable "project_name" {
  description = "Name prefix and tag for all resources"
  type        = string
  default     = "rag-devops"
}

variable "app_instance_type" {
  description = "Instance type for the application server"
  type        = string
  default     = "m7i-flex.large"
  validation {
    condition     = contains(["t3.micro", "t3.small", "c7i-flex.large", "m7i-flex.large"], var.app_instance_type)
    error_message = "Only free-plan x86 types are allowed: t3.micro, t3.small, c7i-flex.large, m7i-flex.large."
  }
}

variable "monitor_instance_type" {
  description = "Instance type for the monitoring server"
  type        = string
  default     = "t3.small"
  validation {
    condition     = contains(["t3.micro", "t3.small", "c7i-flex.large", "m7i-flex.large"], var.monitor_instance_type)
    error_message = "Only free-plan x86 types are allowed: t3.micro, t3.small, c7i-flex.large, m7i-flex.large."
  }
}

variable "my_ip_cidr" {
  description = "Your public IP as a /32 CIDR, e.g. 203.0.113.7/32"
  type        = string
  validation {
    condition     = can(cidrhost(var.my_ip_cidr, 0)) && endswith(var.my_ip_cidr, "/32")
    error_message = "my_ip_cidr must be a single IP in /32 form, e.g. 203.0.113.7/32."
  }
}

variable "app_volume_gb" {
  description = "Root disk size for the app server (GB)"
  type        = number
  default     = 30
}

variable "monitor_volume_gb" {
  description = "Root disk size for the monitoring server (GB)"
  type        = number
  default     = 12
}

variable "public_key_path" {
  description = "Path to the SSH public key to register in AWS"
  type        = string
  default     = "~/.ssh/rag-devops.pub"
}
