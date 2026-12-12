#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="${CODEX_HOME:-$HOME/.codex}/config.toml"
python3 -I "$REPO_ROOT/scripts/_hook_config.py" install "$CONFIG"
echo "Installed Quiet Clock UserPromptSubmit hook."
