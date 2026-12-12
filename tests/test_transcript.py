from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quiet_clock.transcript import compact_text, find_messages, load_timeline, resolve_thread


class TranscriptTests(unittest.TestCase):
    def test_damage_does_not_invent_a_recent_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rollout-example.jsonl"
            rows = [
                json.dumps({"timestamp": ts, "type": "event_msg", "payload": {"type": "user_message", "message": "hello"}})
                for ts in [None, 1, "not-a-time", "2030-06-01T13:15:00Z"]
            ]
            rows.extend([
                json.dumps({"timestamp": "2030-06-01T13:16:00Z", "type": "event_msg", "payload": {"type": []}}),
                json.dumps({"timestamp": "2030-06-01T13:17:00Z", "type": "response_item",
                            "payload": {"type": "message", "role": { "invalid": True }}}),
            ])
            path.write_bytes(b'[]\n\xff\n' + "\n".join(rows).encode() + b'\n{"partial"')
            items = load_timeline(path)
            self.assertEqual([item.as_dict()["timestamp_utc"] for item in items], ["2030-06-01T13:15:00Z"])

    def test_snippet_cap_includes_ellipsis(self) -> None:
        for cap in range(12):
            self.assertLessEqual(len(compact_text("one two three", cap)), cap)

    def test_load_timeline_from_event_messages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rollout.jsonl"
            path.write_text(
                "\n".join(
                    [
                        json.dumps({"timestamp": "2026-05-03T01:00:00Z", "type": "event_msg", "payload": {"type": "user_message", "message": "hello clock"}}),
                        json.dumps({"timestamp": "2026-05-03T01:00:02Z", "type": "event_msg", "payload": {"type": "agent_message", "message": "hello back"}}),
                        json.dumps({"timestamp": "2026-05-03T01:00:03Z", "type": "event_msg", "payload": {"type": "task_started", "turn_id": "turn-1"}}),
                    ]
                )
                + "\n"
            )
            items = load_timeline(path)
            self.assertEqual([item.role for item in items], ["user", "assistant", "system"])
            self.assertEqual(items[2].turn_id, "turn-1")

    def test_resolve_thread_accepts_existing_session_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sessions_root = Path(tmp) / "sessions"
            sessions_root.mkdir()
            path = sessions_root / "rollout-test.jsonl"
            path.write_text("")
            with patch("quiet_clock.transcript.SESSIONS_ROOT", sessions_root):
                ref = resolve_thread(str(path))
            self.assertIsNotNone(ref)
            self.assertEqual(ref.rollout_path, str(path.resolve()))

    def test_resolve_thread_rejects_outside_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rollout-test.jsonl"
            path.write_text("")
            with patch("quiet_clock.transcript.STATE_DB", Path(tmp) / "absent.sqlite"):
                self.assertIsNone(resolve_thread(str(path)))

    def test_resolve_thread_does_not_default_to_latest(self) -> None:
        with patch.dict(os.environ, {"CODEX_THREAD_ID": "", "CODEX_SESSION_ID": ""}):
            self.assertIsNone(resolve_thread())

    def test_find_messages_can_suppress_snippets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sessions_root = Path(tmp) / "sessions"
            sessions_root.mkdir()
            path = sessions_root / "rollout-test.jsonl"
            path.write_text(
                json.dumps(
                    {
                        "timestamp": "2026-05-03T01:00:00Z",
                        "type": "event_msg",
                        "payload": {"type": "user_message", "message": "private timing question"},
                    }
                )
                + "\n"
            )
            with patch("quiet_clock.transcript.SESSIONS_ROOT", sessions_root):
                result = find_messages("timing", thread_id=str(path), include_snippets=False)
            self.assertTrue(result["ok"])
            self.assertNotIn("snippet", result["matches"][0])
            self.assertNotIn("rollout_path", result["thread"])


if __name__ == "__main__":
    unittest.main()
