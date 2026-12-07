"""Shared helpers for the claude-sec test suite (standard library only)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEMPLATE = REPO / "_claude"
CLAUDE_SEC = REPO / "claude-sec"


def git_env(home: Path) -> dict:
    """Environment that keeps the user's own git and Claude Code
    configuration out of the tests."""
    env = dict(os.environ)
    for name in list(env):
        if name.startswith(("GIT_", "CLAUDE_SEC_")):
            del env[name]
    env.update({
        "HOME": str(home),
        "NO_COLOR": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    })
    return env


class TempDirTest(unittest.TestCase):
    """Gives every test a fresh, fully resolved temporary directory."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="claude-sec-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    @staticmethod
    def write(path: Path, text: str = "") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    @staticmethod
    def load_json(path: Path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)


def run(cmd, *, cwd=None, env=None, stdin="", timeout=120):
    return subprocess.run(
        [str(c) for c in cmd], cwd=cwd, env=env, input=stdin,
        capture_output=True, text=True, timeout=timeout,
    )
