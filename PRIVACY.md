# Privacy

Quiet Clock is a local-only timing helper for Codex. It has no network client and no background service.

## What Quiet Clock Reads

During normal use, Quiet Clock may read:

- Codex hook input passed on stdin.
- Local Codex transcript/session files when a timeline tool needs chronology.
- The local Codex session index in read-only SQLite mode.

The `now` tool, including its optional deadline calculation, reads no transcript data. It does not store deadlines.

The local server returns results to its caller. When used in Codex, those results become model context. Quiet Clock does not control how the caller processes or retains that context.

## What Quiet Clock Writes

During normal hook and MCP operation, Quiet Clock writes nothing.

The plugin package is only a distribution wrapper around the same local hook and MCP server. It does not change what Quiet Clock reads or writes during normal operation.

The install scripts intentionally update local Codex configuration:

- `scripts/install_hook.sh` adds a marked hook block to `~/.codex/config.toml`.
- `scripts/uninstall_hook.sh` removes only that marked hook block.
- `scripts/install_mcp.sh` registers the local `quiet_clock` MCP server with Codex.

## What Quiet Clock Never Does

Quiet Clock does not:

- Send transcript content over the network.
- Run a daemon, watcher, cron job, launch agent, or HTTP server.
- Write memory or mutate Codex transcript files.
- Contact third parties.
- Push to GitHub.

## Transcript Privacy Controls

Timeline tools default to the current thread when the caller passes the hook-injected `session/thread id`. They do not silently fall back to the latest local thread unless `allow_latest=true` is passed explicitly.

Quiet Clock refuses arbitrary transcript paths. Transcript reads are limited to Codex rollout JSONL files under the configured Codex sessions root.

Timeline outputs support:

- `include_snippets=false` to omit message snippets, the thread title and working directory. Thread and event IDs, roles and timestamps remain available.
- `snippet_chars` to cap snippet length.
- `debug_paths=true` to include raw local transcript paths only when debugging.

The optional demo creates and removes a temporary example thread. It does not open your Codex sessions. The hook's previous-prompt check reads only the tail of the current local transcript, up to 5 MB. History tools may read the entire requested transcript even when snippets are off.
