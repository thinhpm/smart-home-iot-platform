#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
config=$(mktemp -d)
trap 'rm -rf "$config"' EXIT
mkdir "$config/packages"
cp infrastructure/homeassistant/configuration.yaml "$config/"
cp modules/voice_ac_control/config/package.yaml "$config/packages/voice_ac_control.yaml"
image=$(docker compose -f infrastructure/docker-compose.yml config --images)
docker run --rm --user "$(id -u):$(id -g)" -v "$config:/config" --entrypoint python "$image" -m homeassistant --script check_config -c /config
docker run --rm --network none -v "$PWD:/project:ro" -w /project --entrypoint python "$image" tests/ha_check.py
