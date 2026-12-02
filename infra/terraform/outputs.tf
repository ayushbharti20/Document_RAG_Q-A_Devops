output "app_public_ip" {
  value = aws_instance.app.public_ip
}

output "app_private_ip" {
  value = aws_instance.app.private_ip
}

output "monitor_public_ip" {
  value = aws_instance.monitor.public_ip
}

output "monitor_private_ip" {
  value = aws_instance.monitor.private_ip
}

output "ami_id" {
  value = data.aws_ami.ubuntu.id
}

output "app_url" {
  value = "http://${aws_instance.app.public_ip}:8000"
}

output "nagios_url" {
  value = "http://${aws_instance.monitor.public_ip}/nagios4/"
}

output "ssh_app" {
  value = "ssh -i ~/.ssh/rag-devops ubuntu@${aws_instance.app.public_ip}"
}

output "ssh_monitor" {
  value = "ssh -i ~/.ssh/rag-devops ubuntu@${aws_instance.monitor.public_ip}"
}
