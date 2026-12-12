# Runtime notes

Quiet Clock answers two different questions:

- **What time was it when this prompt arrived?** The `UserPromptSubmit` hook adds a short note to model context. It reads up to the last 5 MB of the requested session log to find the previous user prompt. If there's no valid prompt, it leaves the interval out.
- **When did something happen earlier in this thread?** The local stdio server searches recorded timestamps. It only uses file modification time to choose a file if the caller explicitly allows latest-thread discovery and there's no usable index hit.

An assistant may already have a clock or access to shell time. That's useful for “now.” Neither gives the timestamp of a particular past message.

## History

The reader looks for the local Codex session index and rollout files under `$CODEX_HOME`, defaulting to `~/.codex`. This is a local file format, not a stable API. A new layout, deleted messages, or an ephemeral session can leave gaps. It doesn't recover missing data.

For a repeated phrase, use a role and `occurrence: "first"` or `"latest"`. For an exact reference, use a returned item's `id` as `message_id`. IDs derived from line numbers can change if a file is rewritten.

Turn lookups count from the earliest matching turn event. A gap between prompts isn't a measure of time spent executing tools. The hook notes an hour-long pause, marks six hours as potentially stale, and checks local date boundaries separately. For precise elapsed times, use the millisecond field.

## Packaging

The [direct install](../README.md#install-in-codex) uses a marked TOML block and a local MCP registration. Review the exact hook after installing or moving the checkout. See [hook discovery and trust](https://developers.openai.com/codex/hooks/).

The [plugin](../plugins/quiet-clock/) bundles the same Python code. It uses the Codex compatibility manifest, a stdio server, and a [hook rooted in the plugin directory](https://developers.openai.com/plugins/build/plugins). To register this repository as a marketplace in a compatible Codex CLI:

```bash
codex plugin marketplace add zorkary/codex-quiet-clock
```

Select Quiet Clock in the plugin browser and review the hook. Registering a marketplace is separate from enabling the plugin. Don't also use the direct installers. If the plugin doesn't load in your runtime, disable it before using the scripts.

`scripts/check_plugin_package.sh` compares both copies and exercises the bundled hook from a different working directory. It doesn't install the plugin or verify a specific Codex client.
