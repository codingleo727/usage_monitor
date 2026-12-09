import argparse
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from usage_monitor.config import DISCOVER_CODEX, WslConfig, add_connection_arguments


class ConfigTests(unittest.TestCase):
    def test_defaults_delegate_distribution_and_user_to_wsl(self):
        command = WslConfig().command()
        self.assertEqual(command[:4], ["wsl.exe", "--exec", "sh", "-lc"])
        self.assertNotIn("-d", command)
        self.assertNotIn("-u", command)

    def test_explicit_settings_bypass_shell_and_preserve_literal_path(self):
        path = "/home/example/my codex;$(unused)"
        self.assertEqual(WslConfig("Debian", "example", path).command(), [
            "wsl.exe", "-d", "Debian", "-u", "example", "--exec",
            path, "app-server", "--listen", "stdio://",
        ])

    def test_options_default_to_none_and_accept_overrides(self):
        parser = argparse.ArgumentParser()
        add_connection_arguments(parser)
        self.assertEqual(vars(parser.parse_args([])), {
            "distro": None, "user": None, "codex_path": None,
        })
        self.assertEqual(parser.parse_args(["--distro", "Debian"]).distro, "Debian")

    @unittest.skipIf(os.name == "nt", "Discovery shell checks require POSIX")
    def test_shell_discovery_path_home_fallback_and_missing(self):
        with tempfile.TemporaryDirectory(prefix="usage monitor ") as directory:
            home = Path(directory)
            binary = home / ".local/bin/codex"
            binary.parent.mkdir(parents=True)
            binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            binary.chmod(0o755)
            for search_path in (str(binary.parent), "/nonexistent"):
                result = subprocess.run(
                    ["/bin/sh", "-c", DISCOVER_CODEX],
                    env={"HOME": str(home), "PATH": search_path},
                    capture_output=True, text=True, timeout=5,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(),
                                 ["app-server", "--listen", "stdio://"])
            binary.unlink()
            result = subprocess.run(
                ["/bin/sh", "-c", DISCOVER_CODEX],
                env={"HOME": str(home), "PATH": "/nonexistent"},
                capture_output=True, text=True, timeout=5,
            )
            self.assertEqual(result.returncode, 127)
            self.assertIn("--codex-path", result.stderr)
