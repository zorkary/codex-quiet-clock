#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="${CODEX_HOME:-$HOME/.codex}/config.toml"

if [ ! -f "$CONFIG" ]; then
  echo "No Codex config found at $CONFIG"
  exit 0
fi

python3 -I "$REPO_ROOT/scripts/_hook_config.py" uninstall "$CONFIG"
