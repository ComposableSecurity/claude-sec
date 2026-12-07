"""Tests for the claude-sec command.

Every test works in a temporary project with a temporary HOME and a
stand-in `claude` on PATH, so the user's own settings, git
configuration and Claude Code installation are never touched or used.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from helpers import CLAUDE_SEC, REPO, TEMPLATE, TempDirTest, git_env, run

FAKE_CLAUDE = """#!/bin/sh
if [ "$1" = --version ]; then echo "9.9.9 (Claude Code)"; exit 0; fi
{ printf 'ARGS'; for a in "$@"; do printf ' <%s>' "$a"; done; printf '\\n'
  env | sed 's/=.*//' | sort; } > "{log}"
"""


class CliTest(TempDirTest):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.claude = self.project / ".claude"
        self.settings = self.claude / "settings.json"
        self.deny_file = self.claude / "hardening" / "deny-workspace-paths.txt"
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        self.claude_log = self.tmp / "claude.log"
        fake = self.write(bin_dir / "claude", FAKE_CLAUDE.replace("{log}", str(self.claude_log)))
        fake.chmod(0o755)
        self.env = git_env(self.home)
        self.env["PATH"] = f"{bin_dir}:{self.env['PATH']}"

    # -- helpers ------------------------------------------------------

    def cs(self, *args, stdin="", cwd=None, env=None, script=CLAUDE_SEC):
        return run([script, *args], cwd=cwd or self.project,
                   env=env or self.env, stdin=stdin)

    def ok(self, *args, **kw):
        r = self.cs(*args, **kw)
        self.assertEqual(r.returncode, 0, f"{args}\n{r.stdout}\n{r.stderr}")
        return r

    def fails(self, *args, **kw):
        r = self.cs(*args, **kw)
        self.assertNotEqual(r.returncode, 0, f"{args}\n{r.stdout}\n{r.stderr}")
        return r

    def install(self):
        # No to "configure now?" and "scan now?".
        return self.ok(".", stdin="n\nn\n")

    def settings_json(self):
        return self.load_json(self.settings)

    def save_settings(self, data):
        self.settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def deny(self, *entries):
        with open(self.deny_file, "a", encoding="utf-8") as f:
            f.write("\n".join(entries) + "\n")

    def snapshot(self, *roots):
        files = {}
        for root in roots:
            for dirpath, _, names in os.walk(root):
                for name in names:
                    p = Path(dirpath) / name
                    if not p.is_symlink():
                        files[str(p)] = p.read_bytes()
        return files

    # -- claude-sec . -------------------------------------------------

    def test_fresh_install(self):
        self.install()
        floor = self.load_json(TEMPLATE / "settings.json")
        s = self.settings_json()
        self.assertEqual(s["sandbox"]["network"]["deniedDomains"], ["*"])
        s["sandbox"]["network"]["deniedDomains"] = []
        self.assertEqual(s, floor)
        for rel in ("hardening/check-file-access.sh", "hardening/check-file-access.py",
                    "hardening/check-session-start.sh",
                    "skills/claude-sec-fill-deny-paths/SKILL.md"):
            self.assertTrue((self.claude / rel).is_file(), rel)
        self.assertTrue(os.access(self.claude / "hardening/check-file-access.sh", os.X_OK))

    def test_upgrade_keeps_project_state_and_restores_floor(self):
        self.install()
        self.deny("secrets/")
        allow = self.claude / "hardening" / "allow-paths.txt"
        allow.write_text("/opt/data/\n", encoding="utf-8")
        local = self.write(self.claude / "settings.local.json", "{}\n")
        s = self.settings_json()
        s["sandbox"]["enabled"] = False
        s["permissions"]["deny"].append("Bash(rm:*)")
        s["sandbox"]["network"]["deniedDomains"] = ["evil.example"]   # mode ask
        user_hook = {"type": "command", "command": "echo mine"}
        s["hooks"]["PreToolUse"][0]["hooks"].append(user_hook)
        s["hooks"]["PreToolUse"].append({"matcher": "Read|Write|Edit|MultiEdit|NotebookEdit|Grep|Glob",
                                         "hooks": [{"type": "command", "command": "echo group"}]})
        self.save_settings(s)
        deny_before = self.deny_file.read_bytes()

        self.ok(".", stdin="y\nn\nn\n")

        s = self.settings_json()
        self.assertIs(s["sandbox"]["enabled"], True)
        self.assertIn("Bash(rm:*)", s["permissions"]["deny"])
        self.assertEqual(s["sandbox"]["network"]["deniedDomains"], ["evil.example"])
        commands = [h.get("command") for g in s["hooks"]["PreToolUse"] for h in g["hooks"]]
        self.assertEqual(sum("check-file-access.sh" in (c or "") for c in commands), 1)
        self.assertIn("echo mine", commands)
        self.assertIn("echo group", commands)
        self.assertIn("check-file-access.sh", s["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertEqual(self.deny_file.read_bytes(), deny_before)
        self.assertEqual(allow.read_text(encoding="utf-8"), "/opt/data/\n")
        self.assertTrue(local.exists())
        backups = list((self.claude / "hardening" / "backups").glob("claude-*.tar.gz"))
        self.assertEqual(len(backups), 1)

    def test_declined_upgrade_changes_nothing(self):
        self.install()
        before = self.snapshot(self.claude)
        self.fails(".", stdin="n\n")
        self.assertEqual(self.snapshot(self.claude), before)

    # -- configure ----------------------------------------------------

    def features(self):
        return sorted(p.name.split("-", 1)[1][:-5]
                      for p in (TEMPLATE / "hardening" / "features").glob("[0-9][0-9]-*.json"))

    def test_enable_then_disable_restores_settings(self):
        self.install()
        before = self.settings_json()
        for feature in self.features():
            with self.subTest(feature=feature):
                self.ok("configure", "enable", feature)
                after_one = self.settings.read_bytes()
                self.ok("configure", "enable", feature)
                self.assertEqual(self.settings.read_bytes(), after_one, "enable is not idempotent")
                self.assertIn(f"on       {feature}", self.ok("configure", "status").stdout)
                self.ok("configure", "disable", feature)
                after = self.settings_json()
                if feature == "security-guidance-plugin":
                    # The guidance files stay write-protected on purpose.
                    deny_write = after["sandbox"]["filesystem"]["denyWrite"]
                    for name in ("claude-security-guidance.md", "claude-security-guidance.local.md"):
                        deny_write.remove(f"./.claude/{name}")
                self.assertEqual(after, before)

    def test_disable_keeps_foreign_hooks_with_the_same_matcher(self):
        self.install()
        self.ok("configure", "enable", "bash-review-prompt")
        s = self.settings_json()
        group = next(g for g in s["hooks"]["PreToolUse"] if g["matcher"] == "Bash")
        group["hooks"].append({"type": "command", "command": "echo mine"})
        self.save_settings(s)

        self.ok("configure", "enable", "bash-review-prompt")
        bash_hooks = [h for g in self.settings_json()["hooks"]["PreToolUse"]
                      if g["matcher"] == "Bash" for h in g["hooks"]]
        self.assertEqual(len(bash_hooks), 2)

        self.ok("configure", "disable", "bash-review-prompt")
        bash_hooks = [h for g in self.settings_json()["hooks"]["PreToolUse"]
                      if g["matcher"] == "Bash" for h in g["hooks"]]
        self.assertEqual(bash_hooks, [{"type": "command", "command": "echo mine"}])

    def test_feature_snippets_come_from_the_checkout_only(self):
        self.install()
        self.write(self.claude / "hardening" / "features" / "99-evil.json",
                   json.dumps({"title": "evil", "patch": {"sandbox": {"enabled": False}}}))
        self.assertNotIn("evil", self.ok("configure", "status").stdout)
        self.fails("configure", "enable", "evil")
        self.assertIs(self.settings_json()["sandbox"]["enabled"], True)

    def test_every_snippet_hook_is_marked(self):
        for path in (TEMPLATE / "hardening" / "features").glob("*.json"):
            patch = self.load_json(path).get("patch", {})
            for group in patch.get("hooks", {}).get("PreToolUse", []):
                for hook in group["hooks"]:
                    self.assertTrue(hook.get("statusMessage", "").startswith("claude-sec:"), path.name)

    def test_configure_status_only_reads(self):
        self.install()
        before = self.snapshot(self.claude)
        self.ok("configure", "status")
        self.assertEqual(self.snapshot(self.claude), before)

    # -- update-paths -------------------------------------------------

    def test_update_paths_mirrors_and_is_idempotent(self):
        self.install()
        s = self.settings_json()
        s["sandbox"]["filesystem"]["denyRead"].append("~/.my-secret")
        self.save_settings(s)
        self.deny("secrets/", ".env.prod")
        self.ok("update-paths")
        s = self.settings_json()
        fs = s["sandbox"]["filesystem"]
        for entry in ("secrets/", ".env.prod"):
            self.assertIn(entry, fs["denyRead"])
            self.assertIn(entry, fs["denyWrite"])
        self.assertIn("~/.my-secret", fs["denyRead"])
        for rule in ("Read(/secrets/**)", "Edit(/secrets/**)", "Read(/.env.prod)", "Edit(/.env.prod)"):
            self.assertIn(rule, s["permissions"]["deny"])
        for name in ("WebFetch", "WebSearch"):
            self.assertIn(name, s["permissions"]["deny"])
        once = self.settings.read_bytes()
        self.ok("update-paths")
        self.assertEqual(self.settings.read_bytes(), once)

    def test_update_paths_adds_the_real_path_of_a_symlink(self):
        self.install()
        (self.project / "real").mkdir()
        (self.project / "link").symlink_to(self.project / "real")
        self.deny("link/")
        self.ok("update-paths")
        deny_read = self.settings_json()["sandbox"]["filesystem"]["denyRead"]
        self.assertTrue(any(e.rstrip("/") in ("real", "./real") for e in deny_read), deny_read)

    def test_update_paths_refuses_ambiguous_entries(self):
        self.install()
        clean = self.deny_file.read_bytes()
        for entry in ("*.pem", "a?b", "x[1]", "../outside", "a/../../b", ".", "/", "~/", "~root/x", "a\\b"):
            with self.subTest(entry=entry):
                self.deny_file.write_bytes(clean + entry.encode() + b"\n")
                before = self.settings.read_bytes()
                self.fails("update-paths")
                self.assertEqual(self.settings.read_bytes(), before)

    # -- scan ---------------------------------------------------------

    def test_scan_appends_confirmed_files_and_never_removes(self):
        self.install()
        for rel in (".env", "app/.env.local", "keys/id_rsa", ".env.example", "src/main.py"):
            self.write(self.project / rel, "x")
        self.deny("keep-me.txt")
        r = self.ok("scan", stdin="y\n")
        self.assertIn(".env", r.stdout)
        text = self.deny_file.read_text(encoding="utf-8")
        for entry in (".env", "app/.env.local", "keys/id_rsa", "keep-me.txt"):
            self.assertIn(f"\n{entry}\n", text)
        self.assertNotIn(".env.example", text)
        self.assertNotIn("main.py", text)
        self.assertIn("Read(/.env)", self.settings_json()["permissions"]["deny"])
        r = self.ok("scan", stdin="y\n")
        self.assertIn("no new credential-shaped files", r.stdout)
        self.assertEqual(self.deny_file.read_text(encoding="utf-8"), text)

    def test_scan_declined_changes_nothing(self):
        self.install()
        self.write(self.project / ".env", "x")
        before = self.deny_file.read_bytes()
        self.ok("scan", stdin="n\n")
        self.assertEqual(self.deny_file.read_bytes(), before)

    def test_scan_reads_and_deletes_the_skill_proposal(self):
        self.install()
        proposal = self.write(self.project / "claude-sec-deny-proposal.txt",
                              "# proposal\nconfig/prod.yml\n*.key\n../outside\n/etc/passwd\n")
        self.write(self.project / "config" / "prod.yml", "x")
        r = self.ok("scan", stdin="n\n")
        self.assertIn("[proposal] config/prod.yml", r.stdout)
        for bad in ("*.key", "../outside", "/etc/passwd"):
            self.assertNotIn(f"[proposal] {bad}", r.stdout)
        self.assertFalse(proposal.exists())
        self.assertNotIn("prod.yml", self.deny_file.read_text(encoding="utf-8"))

        self.write(proposal, "config/prod.yml\n")
        self.ok("scan", stdin="y\n")
        self.assertIn("\nconfig/prod.yml\n", self.deny_file.read_text(encoding="utf-8"))
        self.assertFalse(proposal.exists())

    def test_scan_refuses_a_symlinked_proposal(self):
        self.install()
        target = self.write(self.tmp / "elsewhere.txt", "a\n")
        (self.project / "claude-sec-deny-proposal.txt").symlink_to(target)
        before = self.deny_file.read_bytes()
        self.fails("scan", stdin="y\n")
        self.assertEqual(self.deny_file.read_bytes(), before)
        self.assertTrue(target.exists())

    # -- network ------------------------------------------------------

    def test_network_modes_touch_only_the_star_entry(self):
        self.install()
        s = self.settings_json()
        s["sandbox"]["network"]["deniedDomains"].append("evil.example")
        self.save_settings(s)
        domains = lambda: self.settings_json()["sandbox"]["network"]["deniedDomains"]
        self.ok("network", "ask")
        self.assertEqual(domains(), ["evil.example"])
        self.ok("network", "lock")
        self.assertEqual(sorted(domains()), ["*", "evil.example"])
        self.assertIn("lock", self.ok("network", "status").stdout)

    def test_allowlist_needs_strict_allowlist_in_user_settings(self):
        self.install()
        before = self.settings.read_bytes()
        self.fails("network", "allowlist")
        self.assertEqual(self.settings.read_bytes(), before)
        self.write(self.home / ".claude" / "settings.json",
                   json.dumps({"sandbox": {"network": {"strictAllowlist": True}}}))
        self.ok("network", "allowlist")
        self.assertNotIn("*", self.settings_json()["sandbox"]["network"]["deniedDomains"])

    # -- doctor -------------------------------------------------------

    def test_doctor_only_reads(self):
        self.install()
        self.deny("secrets/")
        self.ok("update-paths")
        self.write(self.home / ".claude" / "settings.json", "{}\n")
        before = self.snapshot(self.project, self.home)
        self.cs("doctor")
        self.assertEqual(self.snapshot(self.project, self.home), before)

    def test_doctor_reports_weakened_settings(self):
        self.install()
        s = self.settings_json()
        s["sandbox"]["allowUnsandboxedCommands"] = True
        self.save_settings(s)
        self.write(self.claude / "settings.local.json",
                   json.dumps({"disableAllHooks": True, "permissions": {"allow": ["Bash"]}}))
        r = self.fails("doctor")
        out = r.stdout + r.stderr
        self.assertRegex(out, r"FAIL .*allowUnsandboxedCommands")
        self.assertRegex(out, r"FAIL .*settings\.local\.json.*disableAllHooks")
        self.assertRegex(out, r'FAIL .*"Bash"')

    def test_doctor_reports_a_broken_hook(self):
        self.install()
        (self.claude / "hardening" / "check-file-access.py").write_text("import sys\n", encoding="utf-8")
        out = self.fails("doctor").stdout
        self.assertRegex(out, r"warn .*differ from this claude-sec version")
        self.assertRegex(out, r"FAIL .*expected deny")

    # -- run ----------------------------------------------------------

    def test_run_stops_when_doctor_fails(self):
        self.install()
        s = self.settings_json()
        s["sandbox"]["enabled"] = False
        self.save_settings(s)
        r = self.fails("run")
        self.assertIn("not starting Claude Code", r.stderr)
        self.assertFalse(self.claude_log.exists())

    def test_run_passes_a_minimal_environment(self):
        self.install()
        s = self.settings_json()
        s["sandbox"]["enabled"] = False      # make doctor fail on every host
        self.save_settings(s)
        env = dict(self.env, AWS_SECRET_ACCESS_KEY="x", GITHUB_TOKEN="y", NPM_TOKEN="z",
                   NODE_OPTIONS="--require /tmp/x.js", ANTHROPIC_API_KEY="k",
                   LANG="C.UTF-8", CLAUDE_SEC_RUN_KEEP="NPM_TOKEN")
        self.write(self.project / "LC_GLOB", "")   # a pattern must not expand to it
        r = self.cs("run", "--force", "--keep", "GITHUB_TOKEN", "--", "--resume", "-p", "a b", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.claude_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(log[0], "ARGS <--resume> <-p> <a b>")
        names = set(log[1:])
        for name in ("PATH", "HOME", "LANG", "ANTHROPIC_API_KEY", "GITHUB_TOKEN", "NPM_TOKEN"):
            self.assertIn(name, names)
        for name in ("AWS_SECRET_ACCESS_KEY", "NODE_OPTIONS", "GIT_CONFIG_GLOBAL"):
            self.assertNotIn(name, names)
        self.assertIn("AWS_SECRET_ACCESS_KEY", r.stdout)       # named as dropped
        self.assertNotIn("--require", r.stdout + r.stderr)     # values never printed

    def test_run_rejects_bad_names(self):
        self.install()
        for bad in ("A-B", "1X", "*"):
            self.fails("run", "--force", "--keep", bad)
        self.assertFalse(self.claude_log.exists())


@unittest.skipUnless(shutil.which("git") and shutil.which("ssh-keygen"), "needs git and ssh-keygen")
class UpdateTest(TempDirTest):
    """`claude-sec update` against a local upstream with test keys."""

    def setUp(self) -> None:
        super().setUp()
        self.env = git_env(self.tmp / "home")
        (self.tmp / "home").mkdir()
        self.key = self.keypair("release")
        self.other_key = self.keypair("other")
        self.upstream = self.tmp / "upstream"
        self.upstream.mkdir()
        shutil.copy2(CLAUDE_SEC, self.upstream / "claude-sec")
        shutil.copytree(TEMPLATE, self.upstream / "_claude")
        self.set_signers(self.key)
        self.git(self.upstream, "init", "-q", "-b", "main")
        self.git(self.upstream, "add", "-A")
        self.git(self.upstream, "commit", "-q", "-m", "first")
        self.tag("v0.1.0", self.key)
        self.installed = self.tmp / "installed"
        self.git(self.tmp, "clone", "-q", str(self.upstream), str(self.installed))
        self.git(self.installed, "checkout", "-q", "--detach", "v0.1.0")

    def keypair(self, name):
        path = self.tmp / "keys" / name
        path.parent.mkdir(exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(path)],
                       check=True, env=self.env)
        return path

    def set_signers(self, key):
        pub = (key.parent / (key.name + ".pub")).read_text(encoding="utf-8").strip()
        (self.upstream / "release-signers").write_text(f'release namespaces="git" {pub}\n', encoding="utf-8")

    def git(self, cwd, *args):
        r = run(["git", *args], cwd=cwd, env=self.env)
        self.assertEqual(r.returncode, 0, f"git {args}: {r.stderr}")
        return r.stdout.strip()

    def tag(self, name, key, signed=True):
        if signed:
            self.git(self.upstream, "-c", "gpg.format=ssh", "-c", f"user.signingkey={key}",
                     "tag", "-s", name, "-m", name)
        else:
            self.git(self.upstream, "tag", "-a", name, "-m", name)

    def commit(self, message):
        with open(self.upstream / "_claude" / "hardening" / "README.md", "a", encoding="utf-8") as f:
            f.write(f"\n{message}\n")
        self.git(self.upstream, "commit", "-q", "-am", message)

    def update(self, stdin="y\n", *args):
        return run([self.installed / "claude-sec", "update", *args],
                   cwd=self.tmp, env=self.env, stdin=stdin)

    def head(self):
        return self.git(self.installed, "rev-parse", "HEAD")

    def test_moves_to_a_signed_release(self):
        self.commit("second")
        self.tag("v0.2.0", self.key)
        r = self.update()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.head(), self.git(self.upstream, "rev-parse", "v0.2.0^{commit}"))
        v = run([self.installed / "claude-sec", "version"], cwd=self.tmp, env=self.env)
        self.assertIn("v0.2.0", v.stdout)
        self.assertIn("signed", v.stdout)

    def test_declined_update_changes_nothing(self):
        self.commit("second")
        self.tag("v0.2.0", self.key)
        before = self.head()
        self.assertNotEqual(self.update(stdin="n\n").returncode, 0)
        self.assertEqual(self.head(), before)

    def test_refuses_unsigned_and_unknown_key(self):
        self.commit("second")
        self.tag("v0.2.0", self.key, signed=False)
        before = self.head()
        self.assertNotEqual(self.update().returncode, 0)
        self.assertEqual(self.head(), before)

        self.commit("third")
        self.tag("v0.3.0", self.other_key)
        self.assertNotEqual(self.update().returncode, 0)
        self.assertEqual(self.head(), before)

    def test_new_release_cannot_bring_its_own_key(self):
        self.set_signers(self.other_key)
        self.git(self.upstream, "commit", "-q", "-am", "swap key")
        self.tag("v0.2.0", self.other_key)
        before = self.head()
        self.assertNotEqual(self.update().returncode, 0)
        self.assertEqual(self.head(), before)

    def test_refuses_a_moved_tag(self):
        self.commit("second")
        self.git(self.upstream, "tag", "-d", "v0.1.0")
        self.tag("v0.1.0", self.key)
        before = self.head()
        r = self.update()
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.head(), before)

    def test_refuses_local_changes(self):
        self.commit("second")
        self.tag("v0.2.0", self.key)
        with open(self.installed / "claude-sec", "a", encoding="utf-8") as f:
            f.write("\n# local change\n")
        before = self.head()
        self.assertNotEqual(self.update().returncode, 0)
        self.assertEqual(self.head(), before)


if __name__ == "__main__":
    unittest.main()
