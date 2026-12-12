import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
BEGIN = b"# BEGIN QUIET_CLOCK HOOK\n"
END = b"# END QUIET_CLOCK HOOK\n"


class HookConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        # A versioned interpreter's bin directory need not contain a python3 alias.
        (self.home / "python3").symlink_to(sys.executable)
        self.root = self.home / """test path 'a' "b" \\ $x; &"""
        self.config = self.home / "fake home" / "config.toml"
        scripts = self.root / "scripts"
        scripts.mkdir(parents=True)
        for name in ("install_hook.sh", "uninstall_hook.sh", "_hook_config.py"):
            shutil.copyfile(SCRIPTS / name, scripts / name)

    def run_script(self, action, *, reject=False):
        result = subprocess.run(
            ["/bin/bash", self.root / "scripts" / f"{action}_hook.sh"],
            cwd=self.home,
            env={
                "HOME": str(self.home),
                "CODEX_HOME": str(self.config.parent),
                "PATH": os.pathsep.join([str(self.home), os.defpath]),
            },
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode != 0, reject, result.stderr)
        if reject:
            self.assertIn(b"config unchanged", result.stderr)

    def test_quoted_command_and_repeat_install(self):
        self.run_script("uninstall")
        self.assertFalse(self.config.exists())
        self.run_script("install")
        first = self.config.read_bytes()
        hook = tomllib.loads(first.decode())["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(
            shlex.split(hook["command"]), ["python3", str(self.root / "quiet_clock/hook.py")]
        )
        self.assertEqual(hook["timeoutSec"], 2)
        self.run_script("install")
        self.assertEqual(self.config.read_bytes(), first)
        self.run_script("uninstall")
        self.assertEqual(self.config.read_bytes(), b"")

    def test_round_trip_retains_single_line_ending(self):
        original = b"value = 1  \n"
        self.config.parent.mkdir()
        self.config.write_bytes(original)
        self.run_script("install")
        self.run_script("uninstall")
        self.assertEqual(self.config.read_bytes(), original)

    def test_codex_inserts_server_before_end_marker(self):
        self.run_script("install")
        hook = self.config.read_bytes()
        server = b'[mcp_servers.quiet_clock]\ncommand = "python3"\n'
        combined = hook.replace(END, b"\n" + server + END)
        self.config.write_bytes(combined)
        self.run_script("install")
        self.assertEqual(self.config.read_bytes(), hook + server)
        self.config.write_bytes(combined)
        self.run_script("uninstall")
        self.assertEqual(self.config.read_bytes(), server)

    def test_preserves_surrounding_bytes(self):
        before = b'# keep  \r\nvalue = "ok"  \r\n\r\n'
        after = b'[other]\r\nkeep = true  '
        self.config.parent.mkdir()
        self.config.write_bytes(before)
        self.run_script("install")
        installed = self.config.read_bytes()
        self.assertIn(BEGIN.rstrip() + b"\r\n", installed)
        self.config.write_bytes(installed + after)
        self.run_script("install")
        self.assertEqual(self.config.read_bytes(), installed + after)
        self.run_script("uninstall")
        self.assertEqual(self.config.read_bytes(), before + after)
        self.run_script("uninstall")
        self.assertEqual(self.config.read_bytes(), before + after)

    def test_ambiguous_or_unrelated_content_is_untouched(self):
        self.run_script("install")
        block = self.config.read_bytes()
        for markers in (
            BEGIN, END, END + BEGIN, BEGIN + block, block + END, block * 2,
            BEGIN + b"unrelated = 1\n" + END, b"note = '''\n" + block + b"'''\n",
        ):
            original = markers + b"[other]\nkeep = true\n"
            for action in ("install", "uninstall"):
                with self.subTest(action=action, markers=markers):
                    self.config.write_bytes(original)
                    self.run_script(action, reject=True)
                    self.assertEqual(self.config.read_bytes(), original)

    def test_invalid_proposed_toml_is_never_written(self):
        self.run_script("install")
        block = self.config.read_bytes()
        for action, original in (
            ("install", b"hooks = false\n"),
            ("uninstall", b"value = 1\n" + block + b"value = 2\n"),
        ):
            with self.subTest(action=action):
                tomllib.loads(original.decode())
                self.config.write_bytes(original)
                self.run_script(action, reject=True)
                self.assertEqual(self.config.read_bytes(), original)
