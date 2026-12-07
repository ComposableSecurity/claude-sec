"""Tests for the file-access hook (check-file-access.sh / .py).

Each test installs the hook into a temporary project and feeds it
PreToolUse events on stdin, the way Claude Code does. A deny is a JSON
object on stdout; an allow prints nothing.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import unicodedata
from pathlib import Path

from helpers import TEMPLATE, TempDirTest, run

BASH = shutil.which("bash")


class HookTest(TempDirTest):
    def setUp(self) -> None:
        super().setUp()
        self.project = self.tmp / "project"
        self.claude = self.project / ".claude"
        hardening = self.claude / "hardening"
        hardening.mkdir(parents=True)
        for name in ("check-file-access.sh", "check-file-access.py"):
            shutil.copy2(TEMPLATE / "hardening" / name, hardening / name)
        shutil.copy2(TEMPLATE / "settings.json", self.claude / "settings.json")
        self.allow_file = self.write(hardening / "allow-paths.txt", "# none\n")
        self.deny_file = self.write(hardening / "deny-workspace-paths.txt", "# none\n")
        self.wrapper = hardening / "check-file-access.sh"
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    # -- helpers ------------------------------------------------------

    def hook(self, payload, env=None) -> str:
        """Run the hook; return its stdout (empty on allow)."""
        data = payload if isinstance(payload, str) else json.dumps(payload)
        result = run([BASH, self.wrapper], stdin=data, env=env,
                     cwd=self.project)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def event(self, tool, path, cwd=None, **extra):
        key = {"NotebookEdit": "notebook_path", "Grep": "path",
               "Glob": "path"}.get(tool, "file_path")
        tool_input = dict(extra)
        if path is not None:
            tool_input[key] = str(path)
        return {"tool_name": tool, "tool_input": tool_input,
                "cwd": str(cwd or self.project)}

    def decide(self, tool, path, **kw) -> str:
        out = self.hook(self.event(tool, path, **kw))
        if not out:
            return "allow"
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")
        self.last_reason = decision["permissionDecisionReason"]
        return "deny"

    def assertAllowed(self, tool, path, **kw):
        self.assertEqual(self.decide(tool, path, **kw), "allow", f"{tool} {path}")

    def assertDenied(self, tool, path, **kw):
        self.assertEqual(self.decide(tool, path, **kw), "deny", f"{tool} {path}")

    def deny(self, *entries):
        self.write(self.deny_file, "\n".join(entries) + "\n")

    def allow(self, *entries):
        self.write(self.allow_file, "\n".join(entries) + "\n")

    # -- step 5 and step 2: workspace boundary ------------------------

    def test_project_file_is_allowed(self):
        f = self.write(self.project / "src" / "a.py", "x")
        for tool in ("Read", "Write", "Edit", "MultiEdit"):
            self.assertAllowed(tool, f)
        self.assertAllowed("NotebookEdit", self.project / "n.ipynb")
        self.assertAllowed("Write", self.project / "new" / "file.txt")

    def test_outside_workspace_is_denied(self):
        f = self.write(self.outside / "a.txt", "x")
        for tool in ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit"):
            self.assertDenied(tool, f)
        self.assertDenied("Read", self.project / ".." / "outside" / "a.txt")
        self.assertDenied("Read", "/etc/passwd")

    def test_sibling_with_common_prefix_is_outside(self):
        sibling = self.write(self.tmp / "project2" / "a.txt", "x")
        self.assertDenied("Read", sibling)

    def test_event_cwd_does_not_move_the_workspace(self):
        f = self.write(self.outside / "a.txt", "x")
        self.assertDenied("Read", f, cwd=self.outside)
        self.assertDenied("Grep", None, cwd=self.outside, pattern="x")

    def test_relative_path_is_relative_to_project_root(self):
        self.write(self.project / "a.txt", "x")
        self.assertAllowed("Read", "a.txt", cwd=self.outside)
        self.assertDenied("Read", "../outside/a.txt")

    # -- step 1: allow-paths.txt is read-only -------------------------

    def test_allow_paths_grants_reads_only(self):
        f = self.write(self.outside / "data" / "a.txt", "x")
        self.allow(str(self.outside / "data") + "/")
        for tool in ("Read", "Grep", "Glob"):
            self.assertAllowed(tool, f, pattern="*")
        for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            self.assertDenied(tool, f)
        self.assertDenied("Read", self.write(self.outside / "other.txt", "x"))

    def test_allow_paths_inside_claude_stays_read_only(self):
        f = self.write(self.claude / "notes" / "a.md", "x")
        self.allow(str(self.claude / "notes"))
        self.assertAllowed("Read", f)
        self.assertDenied("Write", f)

    # -- step 3: .claude/ ---------------------------------------------

    def test_claude_dir_is_sealed(self):
        for target in (self.wrapper, self.allow_file,
                       self.claude / "hardening" / "check-file-access.py",
                       self.claude / "settings.local.json",
                       self.claude / "skills" / "x" / "SKILL.md",
                       self.claude / "commands" / "new.md"):
            self.assertDenied("Read", target)
            self.assertDenied("Write", target)
        self.assertDenied("Grep", self.claude, pattern="x")
        self.assertDenied("Glob", self.project, pattern=".claude/**")

    def test_settings_and_deny_list_are_readable_never_writable(self):
        for target in (self.claude / "settings.json", self.deny_file):
            for tool in ("Read", "Grep", "Glob"):
                self.assertAllowed(tool, target, pattern="*")
            for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
                self.assertDenied(tool, target)
        self.decide("Write", self.deny_file)
        self.assertIn("claude-sec scan", self.last_reason)

    def test_claude_dir_match_ignores_case_and_normalization(self):
        self.assertDenied("Write", self.project / ".CLAUDE" / "settings.json")
        self.assertDenied("Read", self.project / ".Claude" / "hardening" / "x")
        # The read exception stays exact: another spelling is not it.
        self.assertDenied("Read", self.project / ".claude" / "SETTINGS.json")

    # -- step 4: deny-workspace-paths.txt -----------------------------

    def test_deny_entries(self):
        self.deny("secrets/", ".env.prod", "config/db.yml")
        s = self.write(self.project / "secrets" / "k.txt", "x")
        self.assertDenied("Read", s)
        self.assertDenied("Read", self.project / "secrets")
        self.assertDenied("Write", self.project / "secrets" / "new.txt")
        self.assertDenied("Edit", self.project / ".env.prod")
        self.assertDenied("Read", self.project / "config" / "db.yml")
        self.assertDenied("Grep", self.project / "secrets", pattern="x")
        self.assertDenied("Glob", self.project, pattern="secrets/*.txt")
        self.assertAllowed("Read", self.project / "secrets2" / "a")
        self.assertAllowed("Read", self.project / "config" / "app.yml")

    def test_deny_reason_names_tool_target_policy_and_entry(self):
        self.deny("secrets/")
        self.decide("Read", self.project / "secrets" / "a")
        for part in ("Read", str(self.project / "secrets" / "a"),
                     "deny-workspace-paths.txt", "'secrets/'"):
            self.assertIn(part, self.last_reason)

    def test_deny_entries_ignore_case_and_normalization(self):
        cafe_nfc = unicodedata.normalize("NFC", "café")
        cafe_nfd = unicodedata.normalize("NFD", cafe_nfc)
        self.deny(".env.prod", cafe_nfc + "/")
        self.assertDenied("Read", self.project / ".ENV.PROD")
        self.assertDenied("Read", self.project / cafe_nfd / "a")

    def test_comments_only_deny_list_is_valid(self):
        self.write(self.deny_file, "# nothing\n\n   \n")
        self.assertAllowed("Read", self.project / "a.txt")

    def test_missing_policy_file_denies(self):
        self.deny_file.unlink()
        self.assertDenied("Read", self.project / "a.txt")
        self.assertIn("missing", self.last_reason)
        self.write(self.deny_file, "# none\n")
        self.allow_file.unlink()
        self.assertDenied("Read", self.project / "a.txt")

    # -- symlinks and hard links --------------------------------------

    def test_symlink_is_resolved(self):
        out = self.write(self.outside / "a.txt", "x")
        (self.project / "link_out").symlink_to(out)
        self.assertDenied("Read", self.project / "link_out")
        (self.project / "link_settings").symlink_to(self.claude / "settings.json")
        self.assertDenied("Write", self.project / "link_settings")
        (self.project / "link_dir").symlink_to(self.claude)
        self.assertDenied("Read", self.project / "link_dir" / "hardening" / "x")
        self.deny("secrets/")
        self.write(self.project / "secrets" / "k", "x")
        (self.project / "link_secret").symlink_to(self.project / "secrets" / "k")
        self.assertDenied("Read", self.project / "link_secret")

    def test_symlink_loop_denies(self):
        (self.project / "loop_a").symlink_to(self.project / "loop_b")
        (self.project / "loop_b").symlink_to(self.project / "loop_a")
        self.assertDenied("Read", self.project / "loop_a")

    def test_hard_links(self):
        link = self.project / "allow-copy.txt"
        os.link(self.allow_file, link)
        self.assertDenied("Read", link)
        self.assertIn("hard link", self.last_reason)

        self.deny("secret.txt")
        secret = self.write(self.project / "secret.txt", "x")
        os.link(secret, self.project / "other-name.txt")
        self.assertDenied("Read", self.project / "other-name.txt")

        plain = self.write(self.project / "plain.txt", "x")
        os.link(plain, self.project / "plain2.txt")
        self.assertAllowed("Read", plain)
        self.assertDenied("Write", plain)

    # -- search tools --------------------------------------------------

    def test_search_tools_use_cwd_as_default_path(self):
        self.assertAllowed("Grep", None, pattern="x")
        self.assertAllowed("Glob", None, pattern="**/*.py")
        self.assertDenied("Grep", None, cwd=self.outside, pattern="x")

    def test_glob_pattern_cannot_leave_path(self):
        self.assertDenied("Glob", self.project, pattern="../outside/*")
        self.assertDenied("Glob", self.project, pattern="/etc/*")
        self.assertAllowed("Glob", self.project, pattern="src/**/*.py")

    # -- malformed input fails closed ---------------------------------

    def test_malformed_input_denies(self):
        for payload in ("", "   ", "{not json", "[]", "42"):
            self.assertTrue(self.hook(payload), repr(payload))
        for event in (
            {"tool_name": "Read"},
            {"tool_name": "Read", "tool_input": "a.txt"},
            {"tool_name": "Read", "tool_input": {}},
            {"tool_name": "Read", "tool_input": {"file_path": ""}},
            {"tool_name": "Read", "tool_input": {"file_path": 3}},
            {"tool_name": "Grep", "tool_input": {"pattern": "x"}},
            {"tool_name": "Glob", "tool_input": {"path": str(self.project)},
             "cwd": str(self.project)},
        ):
            self.assertTrue(self.hook(event), event)

    def test_other_tools_pass_through(self):
        self.assertEqual(self.hook({"tool_name": "mcp__x__y", "tool_input": {}}), "")

    # -- the wrapper ---------------------------------------------------

    def _tools_dir(self, *names) -> Path:
        """A PATH directory outside the project with only `names`."""
        d = self.tmp / "tools"
        d.mkdir(exist_ok=True)
        for name in names:
            real = shutil.which(name)
            self.assertIsNotNone(real, name)
            (d / name).symlink_to(real)
        return d

    def _wrapper_reason(self, path_value: str) -> str:
        env = {"PATH": path_value, "HOME": str(self.tmp)}
        out = self.hook(self.event("Read", self.project / "a.txt"), env=env)
        self.assertTrue(out, "expected a deny")
        return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]

    def test_wrapper_fails_closed_without_python(self):
        tools = self._tools_dir("dirname")
        self.assertIn("no Python interpreter", self._wrapper_reason(str(tools)))

    def test_wrapper_ignores_python_inside_project_and_relative_entries(self):
        planted = self.write(self.project / "bin" / "python3", "#!/bin/sh\nexit 0\n")
        planted.chmod(0o755)
        tools = self._tools_dir("dirname")
        for path_value in (f"{self.project / 'bin'}:{tools}", f"bin:{tools}"):
            self.assertIn("no Python interpreter", self._wrapper_reason(path_value))

    def test_wrapper_uses_isolated_python(self):
        # PYTHONPATH with a module that would break `import json` must
        # not reach the hook.
        evil = self.write(self.tmp / "evil" / "json.py", "raise SystemExit('pwned')\n")
        env = dict(os.environ, PYTHONPATH=str(evil.parent))
        out = self.hook(self.event("Read", self.outside / "x"), env=env)
        self.assertIn('"deny"', out)


if __name__ == "__main__":
    import unittest
    unittest.main()
