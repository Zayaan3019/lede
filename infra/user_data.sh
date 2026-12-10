#!/bin/bash
# First boot only. Deploys run deploy/deploy-ec2.sh on the host via SSM.
set -euo pipefail
dnf update -y
dnf install -y docker cronie
systemctl enable --now docker crond
fallocate -l 2G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
mkdir -p /opt/lede
echo "lede-host ready"
