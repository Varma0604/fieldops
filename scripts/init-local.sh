#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p .local
chmod 700 .local
if [ ! -e .env ]; then
  for name in DB_PASSWORD OPERATOR_TOKEN VIEWER_TOKEN WEBHOOK_SECRET; do
    printf '%s=%s\n' "$name" "$(openssl rand -hex 32)"
  done > .env
fi
viewer=$(sed -n 's/^VIEWER_TOKEN=//p' .env)
[[ $viewer =~ ^[a-f0-9]{64}$ ]] || { echo "Expected generated viewer token in .env" >&2; exit 1; }
cat > .local/prometheus.yml <<YAML
global:
  scrape_interval: 15s
scrape_configs:
  - job_name: fieldops
    authorization:
      credentials: "$viewer"
    static_configs:
      - targets: ['api:8000']
YAML
# Only the bound file needs to be readable by the non-root Prometheus UID.
chmod 644 .local/prometheus.yml
