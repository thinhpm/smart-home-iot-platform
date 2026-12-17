#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p runtime/config/packages
if [[ ! -e runtime/config/configuration.yaml ]]; then
  cp infrastructure/homeassistant/configuration.yaml runtime/config/
fi
docker compose -f infrastructure/docker-compose.yml up -d --wait --wait-timeout 300
