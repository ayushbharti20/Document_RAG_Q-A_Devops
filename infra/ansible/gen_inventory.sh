#!/usr/bin/env bash
# Builds inventory.ini from Terraform outputs.
set -euo pipefail
cd "$(dirname "$0")"
TF=../terraform
APP_PUB=$(terraform -chdir=$TF output -raw app_public_ip)
APP_PRIV=$(terraform -chdir=$TF output -raw app_private_ip)
MON_PUB=$(terraform -chdir=$TF output -raw monitor_public_ip)
MON_PRIV=$(terraform -chdir=$TF output -raw monitor_private_ip)
cat > inventory.ini <<INV
[app]
rag-app ansible_host=${APP_PUB} private_ip=${APP_PRIV}

[monitor]
rag-monitor ansible_host=${MON_PUB} private_ip=${MON_PRIV}

[all:vars]
app_private_ip=${APP_PRIV}
monitor_private_ip=${MON_PRIV}
INV
echo "inventory.ini written:"
cat inventory.ini
