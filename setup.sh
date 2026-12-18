#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
umask 077
private_token=${HA_TOKEN:-}
unset HA_TOKEN
if [[ " $* " == *" --dry-run "* || ${1:-} == preflight || ${1:-} == --help ]]; then
  exec python3 -B -m scripts.provisioning "$@"
fi
exec 9< .
flock -n 9 || { echo "Another platform command is active." >&2; exit 1; }
if [[ ${1:-setup} == setup || ${1:-} == --* ]]; then
  python3 -B -m scripts.provisioning preflight
fi
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv || { echo "Install python3-venv first." >&2; exit 1; }
fi
if ! cmp -s requirements.txt .venv/runtime-requirements.txt || ! .venv/bin/python -c 'import yaml, websocket' 2>/dev/null; then
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/runtime-requirements.txt
fi
export HA_TOKEN="$private_token"
exec .venv/bin/python -m scripts.provisioning "$@"
