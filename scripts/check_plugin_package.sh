#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
plugin_root="$repo_root/plugins/quiet-clock"

required=(
  "$plugin_root/.codex-plugin/plugin.json"
  "$plugin_root/.mcp.json"
  "$plugin_root/hooks/hooks.json"
  "$plugin_root/quiet_clock/__init__.py"
  "$plugin_root/quiet_clock/hook.py"
  "$plugin_root/quiet_clock/mcp_server.py"
  "$plugin_root/quiet_clock/time_context.py"
  "$plugin_root/quiet_clock/transcript.py"
)

for path in "${required[@]}"; do
  [[ -f "$path" ]] || { echo "check_plugin_package: missing $path" >&2; exit 1; }
done

python3 -m json.tool "$plugin_root/.codex-plugin/plugin.json" >/dev/null
python3 -m json.tool "$plugin_root/.mcp.json" >/dev/null
python3 -m json.tool "$plugin_root/hooks/hooks.json" >/dev/null

for file in __init__.py hook.py mcp_server.py time_context.py transcript.py; do
  diff -u "$repo_root/quiet_clock/$file" "$plugin_root/quiet_clock/$file" >/dev/null || {
    echo "check_plugin_package: plugin quiet_clock/$file is out of sync with root package" >&2
    exit 1
  }
done

# Exercise the bundled command outside its checkout, like a user in a different project.
python3 -I - "$plugin_root" <<'PY'
import json, os, subprocess, sys, tempfile
from pathlib import Path

root = Path(sys.argv[1])
hooks = json.loads((root / "hooks/hooks.json").read_text())["hooks"]
cmd = hooks["UserPromptSubmit"][0]["hooks"][0]["command"]
expected = 'python3 "${PLUGIN_ROOT}/quiet_clock/hook.py"'
if cmd != expected:
    raise SystemExit("Unexpected bundled hook command")
with tempfile.TemporaryDirectory() as tmp:
    plugin = Path(tmp) / "example plugin"
    plugin.symlink_to(root, target_is_directory=True)
    out = subprocess.run(
        ["/bin/sh", "-c", cmd], cwd=tmp, input="{}", check=True,
        env={**os.environ, "CODEX_HOME": tmp, "PLUGIN_ROOT": str(plugin)},
        capture_output=True, text=True,
    )
    if "Quiet Clock is active." not in json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]:
        raise SystemExit("Bundled hook did not return timing context")
PY

echo "check_plugin_package: ok"
