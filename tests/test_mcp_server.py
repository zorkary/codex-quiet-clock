from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from quiet_clock.mcp_server import handle_request
from quiet_clock.transcript import ThreadRef


def result_payload(response):
    return json.loads(response["result"]["content"][0]["text"])


def call(name, **arguments):
    params = {"name": name, "arguments": arguments}
    return result_payload(handle_request({"id": 1, "method": "tools/call", "params": params}))


class ClockLookupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.path = root / "rollout-example.jsonl"
        self.enterContext(patch("quiet_clock.transcript.SESSIONS_ROOT", root))
        self.enterContext(patch("quiet_clock.transcript.STATE_DB", root / "absent.sqlite"))
        self.enterContext(patch("quiet_clock.mcp_server.utc_now", return_value=datetime(2030, 6, 1, 18, tzinfo=timezone.utc)))
        events = [
            ("15:30", "task_started", {"turn_id": "example"}),
            ("15:31", "user_message", {"message": "Check the build."}),
            ("15:40", "task_complete", {"turn_id": "example"}),
            ("17:12", "user_message", {"message": "Run the build again."}),
            ("17:55", "agent_message", {"message": "The build passed."}),
        ]
        lines = [
            json.dumps({"timestamp": f"2030-06-01T{time}:00Z", "type": "event_msg", "payload": {"type": kind, **data}})
            for time, kind, data in events
        ]
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def query(self, name, **options):
        return call(name, thread_id=str(self.path), **options)

    def test_first_and_latest_mentions_by_speaker(self):
        query = {"query": "BUILD", "role": "user"}
        first = self.query("elapsed_since", **query, occurrence="first")
        latest = self.query("elapsed_since", **query)
        self.assertEqual(first["elapsed_human"], "2h 29m")
        self.assertEqual(latest["elapsed_human"], "48m")
        self.assertEqual(self.query("elapsed_since", query="build")["elapsed_human"], "5m")
        for which, expected in [("first", first), ("latest", latest)]:
            matches = self.query("find_message", **query, occurrence=which, limit=1)
            self.assertEqual(matches["matches"], [expected["target"]])
            elapsed = self.query("elapsed_since", message_id=expected["target"]["id"])
            self.assertEqual(elapsed["elapsed_ms"], expected["elapsed_ms"])
        for tool in ["find_message", "elapsed_since"]:
            self.assertFalse(self.query(tool, **query, occurrence="middle")["ok"])

    def test_turn_runs_from_start_not_completion(self):
        result = self.query("elapsed_since", turn_id="example")
        self.assertEqual(result["target"]["type"], "task_started")
        self.assertEqual(result["elapsed_ms"], 9_000_000)
        self.path.write_text(self.path.read_text().splitlines()[2] + "\n")
        self.assertFalse(self.query("elapsed_since", turn_id="example")["ok"])

    def test_tool_names_need_a_tool_filter_for_text_search(self):
        event = {
            "timestamp": "2030-06-01T17:59:58.999Z",
            "type": "response_item",
            "payload": {"type": "function_call", "name": "build", "call_id": "test-call"},
        }
        with self.path.open("a") as out:
            print(json.dumps(event), file=out)
        self.assertEqual(self.query("elapsed_since", query="build")["target"]["role"], "assistant")
        matches = self.query("find_message", query="build", role="tool")
        self.assertEqual(matches["matches"][0]["role"], "tool")
        self.assertEqual(self.query("elapsed_since", query="build", role="tool")["elapsed_ms"], 1001)

    def test_future_prompt_cannot_create_a_pause(self):
        with self.path.open("a") as out:
            print(json.dumps({
                "timestamp": "2031-01-01T16:00:00Z", "type": "event_msg",
                "payload": {"type": "user_message", "message": "future prompt"},
            }), file=out)
        self.assertFalse(self.query("elapsed_since", query="future")["ok"])
        report = self.query("staleness_report")
        self.assertEqual(report["latest_user"]["timestamp_utc"], "2030-06-01T17:12:00Z")
        self.assertEqual(len(report["long_gaps"]), 1)

    def test_file_errors_do_not_echo_paths(self):
        with patch("quiet_clock.mcp_server.load_timeline", side_effect=OSError("private-path-marker")):
            result = self.query("thread_timeline", include_snippets=False)
        self.assertFalse(result["ok"])
        self.assertNotIn("private-path-marker", result["error"])

    def test_metadata_mode_omits_title_cwd_and_all_gap_text(self):
        ref = ThreadRef("example", str(self.path), cwd="project-marker", title="title-marker")
        with patch("quiet_clock.mcp_server.resolve_thread", return_value=ref), \
             patch("quiet_clock.transcript.resolve_thread", return_value=ref):
            for tool in ["thread_timeline", "find_message", "elapsed_since", "staleness_report"]:
                with self.subTest(tool=tool):
                    args = {"query": "build"} if tool in {"find_message", "elapsed_since"} else {}
                    result = self.query(tool, **args, include_snippets=False)
                    self.assertTrue(result["ok"])
                    for key in ["cwd", "title", "rollout_path"]:
                        self.assertNotIn(key, result["thread"])
                    self.assertNotIn('"snippet"', json.dumps(result))

    def test_deadline_requires_an_offset_and_never_looks_up_a_thread(self):
        with patch("quiet_clock.mcp_server.resolve_thread", side_effect=AssertionError):
            result = call("now", deadline="2030-06-01T11:45:00-07:00")
            self.assertEqual(result["deadline"], {
                "utc": "2030-06-01T18:45:00Z", "remaining_ms": 2_700_000,
                "remaining_human": "45m", "reached": False,
            })
            for end in ["2030-06-01T18:00:00Z", "2030-05-31T20:00:00+01:00"]:
                deadline = call("now", deadline=end)["deadline"]
                self.assertTrue(deadline["reached"])
                self.assertEqual(deadline["remaining_ms"], 0)
            with patch("quiet_clock.mcp_server.utc_now", return_value=datetime.fromisoformat("2030-11-03T01:30:00-07:00")):
                repeat = call("now", deadline="2030-11-03T01:30:00-08:00")
                self.assertEqual(repeat["deadline"]["remaining_ms"], 3_600_000)
            for bad in ["2030-06-01T18:45:00", "tomorrow", "", 123]:
                self.assertFalse(call("now", deadline=bad)["ok"])
            self.assertNotIn("deadline", call("now"))
            self.assertEqual(call("now", deadline="2030-06-01T18:00:01.001Z")["deadline"]["remaining_ms"], 1001)


class McpServerTests(unittest.TestCase):
    def test_initialize(self) -> None:
        response = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "x"}})
        self.assertEqual(response["result"]["serverInfo"]["name"], "quiet_clock")
        self.assertEqual(response["result"]["protocolVersion"], "x")

    def test_tools_list_contains_required_tools_with_read_only_annotations(self) -> None:
        response = handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = response["result"]["tools"]
        names = {tool["name"] for tool in tools}
        self.assertGreaterEqual(names, {"now", "thread_timeline", "elapsed_since", "find_message", "staleness_report"})
        for tool in tools:
            self.assertTrue(tool["annotations"]["readOnlyHint"])
            self.assertFalse(tool["annotations"]["destructiveHint"])

    def test_call_now(self) -> None:
        response = handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "now", "arguments": {}}})
        result = result_payload(response)
        self.assertTrue(result["ok"])
        self.assertIn("utc", result["time"])
        self.assertIn("local", result["time"])

    def test_timeline_requires_thread_or_explicit_latest(self) -> None:
        with patch.dict(os.environ, {"CODEX_THREAD_ID": "", "CODEX_SESSION_ID": ""}):
            response = handle_request({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "thread_timeline", "arguments": {}}})
        result = result_payload(response)
        self.assertFalse(result["ok"])
        self.assertIn("allow_latest=true", result["error"])

    def test_timeline_suppresses_snippets_and_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sessions_root = Path(tmp) / "sessions"
            sessions_root.mkdir()
            path = sessions_root / "rollout-test.jsonl"
            path.write_text(
                json.dumps(
                    {
                        "timestamp": "2026-05-03T01:00:00Z",
                        "type": "event_msg",
                        "payload": {"type": "user_message", "message": "secret-ish message"},
                    }
                )
                + "\n"
            )
            with patch("quiet_clock.transcript.SESSIONS_ROOT", sessions_root):
                response = handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 6,
                        "method": "tools/call",
                        "params": {
                            "name": "thread_timeline",
                            "arguments": {"thread_id": str(path), "include_snippets": False},
                        },
                    }
                )
        result = result_payload(response)
        self.assertTrue(result["ok"])
        self.assertNotIn("rollout_path", result["thread"])
        self.assertNotIn("snippet", result["items"][0])

    def test_unknown_tool_returns_error(self) -> None:
        response = handle_request({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope", "arguments": {}}})
        self.assertIn("error", response)


if __name__ == "__main__":
    unittest.main()
