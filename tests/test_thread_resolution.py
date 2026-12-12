import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from quiet_clock import transcript as subject


class ThreadResolutionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "sessions"
        self.root.mkdir()
        self.db = self.base / "index.sqlite"
        for override in (
            patch.dict(os.environ, {"HOME": str(self.base), "CODEX_HOME": str(self.base)}, clear=True),
            patch.object(subject, "SESSIONS_ROOT", self.root),
            patch.object(subject, "STATE_DB", self.db),
        ):
            override.start()
            self.addCleanup(override.stop)

    def rollout(self, name, modified, directory=None):
        path = (directory or self.root) / f"rollout-{name}.jsonl"
        path.touch()
        os.utime(path, (modified, modified))
        return path

    def index(self, *rows):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("create table threads (id, rollout_path, updated_at_ms, cwd, title)")
            db.executemany("insert into threads values (?, ?, ?, '', 'sample')", rows)

    def test_default_and_explicit_precedence(self):
        first = self.rollout("first", 10)
        last = self.rollout("last", 20)
        self.index(("first", str(first), 10), ("last", str(last), 20))
        self.assertIsNone(subject.resolve_thread())
        self.assertIsNone(subject.resolve_thread("missing"))
        os.environ["CODEX_SESSION_ID"] = "first"
        self.assertEqual(subject.resolve_thread(allow_latest=True).thread_id, "first")
        os.environ["CODEX_THREAD_ID"] = "last"
        self.assertEqual(subject.resolve_thread().thread_id, "last")
        self.assertEqual(subject.resolve_thread("first", allow_latest=True).thread_id, "first")
        self.assertEqual(subject.resolve_thread(str(first), allow_latest=True).rollout_path, str(first))

    def test_escape_links_never_win(self):
        outside = self.rollout("outside", 90, self.base)
        link = self.root / "rollout-link.jsonl"
        link.symlink_to(outside)
        (self.root / "redirect").symlink_to(self.base, target_is_directory=True)
        self.index(("outside", str(link), 90))
        self.assertIsNone(subject.resolve_thread(str(link)))
        self.assertIsNone(subject.resolve_thread(allow_latest=True))
        inside = self.rollout("inside", 10)
        self.assertEqual(subject.resolve_thread(allow_latest=True).rollout_path, str(inside))

    def test_invalid_candidates_and_nested_rollouts(self):
        (self.root / "rollout-directory.jsonl").mkdir()
        (self.root / "rollout-broken.jsonl").symlink_to("absent")
        (self.root / "rollout-cycle.jsonl").symlink_to("rollout-cycle.jsonl")
        (self.root / "other.jsonl").touch()
        (self.root / "rollout-other.jsonl").symlink_to("other.jsonl")
        self.assertIsNone(subject.resolve_thread(allow_latest=True))
        self.rollout("old", 10)
        nested = self.root / "nested"
        nested.mkdir()
        new = self.rollout("new", 20, nested)
        self.assertEqual(subject.latest_rollout_file(), str(new))

    def test_internal_link_returns_canonical_path(self):
        file = self.rollout("data", 10)
        link = self.root / "rollout-alias.jsonl"
        link.symlink_to(file)
        with patch.object(Path, "rglob", return_value=iter([link])):
            self.assertEqual(subject.latest_rollout_file(), str(file))

    def test_stale_rows_do_not_hide_next_indexed_thread(self):
        self.rollout("unindexed", 90)
        valid = self.rollout("valid", 10)
        older = self.rollout("older", 30)
        self.index(
            ("gone", str(self.root / "rollout-gone.jsonl"), 60),
            ("invalid", "bad\0path", 50),
            ("blob", b"bad", 40),
            ("valid", str(valid), 20),
            ("older", str(older), 10),
        )
        self.assertIsNone(subject.resolve_thread("gone"))
        ref = subject.resolve_thread(allow_latest=True)
        self.assertEqual((ref.thread_id, ref.rollout_path, ref.title), ("valid", str(valid), "sample"))
        self.assertEqual(subject.resolve_thread("gone", allow_latest=True).thread_id, "valid")

    def test_unusable_index_falls_back_only_when_enabled(self):
        self.db.write_bytes(b"not sqlite")
        valid = self.rollout("valid", 10)
        self.assertIsNone(subject.resolve_thread())
        self.assertEqual(subject.resolve_thread(allow_latest=True).rollout_path, str(valid))

    def test_rotation_between_validation_and_stat(self):
        valid = self.rollout("valid", 10)
        gone = self.rollout("gone", 20)
        resolve = subject.resolve_transcript_path

        def rotate(candidate):
            result = resolve(candidate)
            if candidate == gone:
                gone.rename(self.root / "rotated")
            return result

        with patch.object(subject, "resolve_transcript_path", side_effect=rotate):
            self.assertEqual(subject.latest_rollout_file(), str(valid))


if __name__ == "__main__":
    unittest.main()
