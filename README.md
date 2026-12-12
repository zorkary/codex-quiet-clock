# Quiet Clock

**Ask Codex when you first said something, not just what time it is.**

You ask for a build, leave for lunch, then ask for it again. Later, which request does “how long ago did I ask?” mean?

```text
When did I ask for a build? (example thread)
First   2h 15m ago  "Please run the build."
Latest  15m ago  "Can you run the build again?"
```

Quiet Clock reads the timestamps in your local Codex conversation. It can tell your messages apart from the assistant's replies, show gaps between prompts, and flag when “today” has become yesterday. No daemon, network service, API key, or Python dependencies.

## Try it before installing

On macOS or Linux with Python 3.11 or newer:

```bash
git clone https://github.com/zorkary/codex-quiet-clock.git
cd codex-quiet-clock
python3 scripts/demo.py
```

That runs the example above through the real local server. It uses a temporary folder with three made-up messages. It doesn't read your chats or change Codex settings.

## Install in Codex

Use a checkout you plan to keep. You can install either part or both:

```bash
scripts/install_hook.sh
scripts/install_mcp.sh
```

- **Hook:** When you send a prompt, Codex gets the local date, time, thread ID and time since the last user message already in the log. It doesn't post to the chat.
- **MCP server:** Enables history searches and deadline calculations. The installer requires the Codex CLI and replaces any existing registration named `quiet_clock`.

The scripts update your user-level Codex configuration. The hook lives in a marked block in `$CODEX_HOME/config.toml`, normally `~/.codex/config.toml`. If you move the checkout, run the installers again.

Start a **new Codex session**. In the CLI, open `/hooks` to [review the hook command](https://developers.openai.com/codex/hooks/#review-and-trust-hooks). Trust it only if it points to the copy you installed. Check `codex mcp list` for [the local server](https://developers.openai.com/codex/mcp/).

## What to ask

> When did I first ask you to run the build? How long ago was that?

> Show the last five events in this thread. Timestamps and roles only.

> Which decisions did we make before the overnight break?

> How long until 2:30 PM Pacific today? Use today's date and the correct offset.

The hook is a snapshot, not a ticking clock. During a long task, Codex can call `now` again. A gap between messages doesn't prove a process stopped or that anyone was working throughout it.

## Tools

| Tool | What it returns |
| --- | --- |
| `now` | Local and UTC time. Add an ISO 8601 `deadline` with an offset or `Z` for time remaining. No transcript read. |
| `thread_timeline` | The last 25 events in order. Set `last_n` up to 200; tool events are opt-in. |
| `find_message` | Matching messages and IDs. Filter by speaker with `role` and select the first or latest matches. |
| `elapsed_since` | Time since a message ID, the start of a turn, or a text match. |
| `staleness_report` | Gaps of an hour or more between user prompts, date changes and stale-context hints. |

For example, these arguments to `elapsed_since` measure from the **first user request**, even if the assistant repeated the same words later:

```json
{
  "thread_id": "<current thread ID from the hook>",
  "query": "run build",
  "role": "user",
  "occurrence": "first",
  "include_snippets": false
}
```

Text searches match all search terms, ignoring case and word order. The default is `"latest"`. Use `find_message` with `limit: 1` to select one result. For an exact lookup, pass that item's `id` to `elapsed_since` as `message_id`.

For a countdown, call `now` with `{"deadline":"2030-06-01T14:30:00-07:00"}`. It reports a point-in-time answer, including `remaining_ms` and `reached`. It doesn't schedule a reminder or watch a job.

## Privacy and limits

Quiet Clock has no network client. **Tool results are visible to the calling model.** History lookups return short message excerpts by default. Use `include_snippets: false` for timestamps and metadata without excerpts, thread title or working directory. This limits the output, not the local history read. Leave `debug_paths` off to keep the transcript path out of the result.

Pass the current `thread_id`. Without a supplied or environment ID, the server won't choose another conversation unless you explicitly set `allow_latest: true`. That option can select a different project. History depends on locally available session files, not a remote account. [Privacy details](PRIVACY.md)

## Troubleshooting and removal

- **No timing note?** Check `/hooks` and the marked config block. The hook doesn't inject transcript text. Its recent-history check is limited to the last 5 MB.
- **No tools?** Check `codex mcp list` and start a fresh session. To test the integrations offline, run `scripts/smoke_hook.sh` and `scripts/smoke_mcp.sh`.
- **No history?** A thread may have no local transcript yet. The clock still works. Quiet Clock skips malformed or incomplete records instead of dating them “now.”
- **Plugin users:** The [bundled plugin](plugins/quiet-clock/) is an alternative to the scripts. Don't enable both. See [runtime notes](docs/runtime-notes.md).

To undo the direct install:

```bash
scripts/uninstall_hook.sh
codex mcp remove quiet_clock
```

## Development

```bash
python3 -m unittest discover -s tests -v
scripts/check_plugin_package.sh
scripts/public_release_check.sh
```

The release check needs a clean Git checkout. Keep the plugin's Python files identical to the top-level `quiet_clock/` package.

[MIT](LICENSE). A personal project by Zackary Skelly. Not affiliated with, sponsored by, or endorsed by Dragonfly or any employer.
