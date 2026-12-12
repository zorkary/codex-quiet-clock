"""Try the real MCP server on a disposable, invented thread. No Codex install needed."""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


def main() -> None:
    server = Path(__file__).resolve().parents[1] / "quiet_clock" / "mcp_server.py"
    now = datetime.now(timezone.utc)
    messages = [
        (135, "user", "Please run the build."),
        (105, "assistant", "The build passed."),
        (15, "user", "Can you run the build again?"),
    ]
    with tempfile.TemporaryDirectory() as home:
        sessions = Path(home) / "sessions"
        sessions.mkdir()
        thread = sessions / "rollout-demo.jsonl"
        with thread.open("w", encoding="utf-8") as out:
            for minutes, role, text in messages:
                row = {
                    "timestamp": (now - timedelta(minutes=minutes)).isoformat(),
                    "type": "response_item",
                    "payload": {"type": "message", "role": role, "content": text},
                }
                print(json.dumps(row), file=out)

        requests = []
        for which in ("first", "latest"):
            args = dict(thread_id=str(thread), role="user", query="build", occurrence=which)
            requests.append(json.dumps({
                "jsonrpc": "2.0", "id": len(requests) + 1, "method": "tools/call",
                "params": {"name": "elapsed_since", "arguments": args},
            }))
        run = subprocess.run(
            [sys.executable, "-B", str(server)], input="\n".join(requests) + "\n",
            text=True, capture_output=True, check=True, env={**os.environ, "CODEX_HOME": home},
        )
        print("When did I ask for a build? (example thread)")
        for label, line in zip(("First", "Latest"), run.stdout.splitlines(), strict=True):
            result = json.loads(json.loads(line)["result"]["content"][0]["text"])
            if not result["ok"]:
                raise RuntimeError(result["error"])
            print(f'{label:6}  {result["elapsed_human"]} ago  "{result["target"]["snippet"]}"')


if __name__ == "__main__":
    main()
