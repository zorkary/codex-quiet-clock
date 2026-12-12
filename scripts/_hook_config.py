"""Edit just the marked Quiet Clock hook, without reformatting other TOML."""

import json
import shlex
import sys
import tomllib
from pathlib import Path

BEGIN = "# BEGIN QUIET_CLOCK HOOK"
END = "# END QUIET_CLOCK HOOK"


def hook_block(command: str) -> str:
    return f'''{BEGIN}
[[hooks.UserPromptSubmit]]
matcher = ""

[[hooks.UserPromptSubmit.hooks]]
type = "command"
command = {json.dumps(command, ensure_ascii=False)}
timeoutSec = 2
async = false
statusMessage = "Quiet Clock"
{END}
'''


def edit(text: str, block: str) -> str:
    lines = text.splitlines(keepends=True)
    markers = [
        (i, line.strip()) for i, line in enumerate(lines) if line.strip() in (BEGIN, END)
    ]
    newline = "\r\n" if "\r\n" in text else "\n"
    block = block.replace("\n", newline)
    if not markers:
        if block and text and not text.endswith("\n"):
            text += newline
        return text + block

    if [marker for _, marker in markers] != [BEGIN, END]:
        raise SystemExit("Ambiguous Quiet Clock markers; config unchanged.")
    start, stop = markers[0][0], markers[1][0] + 1
    before = "".join(lines[:start])
    # A marker in a multiline string or open array is not a block boundary.
    tomllib.loads(before)
    # Codex can insert the MCP table before a trailing END comment.
    # Preserve the whole table verbatim, outside the replacement markers.
    split = next(
        (i for i in range(start + 1, stop - 1)
         if lines[i].strip() == "[mcp_servers.quiet_clock]"),
        stop - 1,
    )
    old = tomllib.loads("".join(lines[start:split]))
    try:
        command = old["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
    except (KeyError, IndexError, TypeError):
        command = None
    if not isinstance(command, str) or old != tomllib.loads(hook_block(command)):
        raise SystemExit("Unexpected content in Quiet Clock block; config unchanged.")
    return before + block + "".join(lines[split:stop - 1]) + "".join(lines[stop:])


def main(action: str, config: Path) -> None:
    block = ""
    if action == "install":
        hook = Path(__file__).resolve().parents[1] / "quiet_clock" / "hook.py"
        block = hook_block(shlex.join(["python3", str(hook)]))
        print(f"Quiet Clock will add this marked block to {config}:", file=sys.stderr)
        print(block, end="", file=sys.stderr)
    elif action != "uninstall":
        raise SystemExit("Expected install or uninstall.")

    try:
        text = config.read_bytes().decode("utf-8") if config.exists() else ""
        tomllib.loads(text)
        proposed = edit(text, block)
        tomllib.loads(proposed)
    except (tomllib.TOMLDecodeError, UnicodeError):
        raise SystemExit("Invalid TOML; config unchanged.") from None

    if proposed != text:
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_bytes(proposed.encode("utf-8"))
    if action == "uninstall":
        print(
            "Removed Quiet Clock hook." if proposed != text
            else "Quiet Clock hook block was not present."
        )


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
