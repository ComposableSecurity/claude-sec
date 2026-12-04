#!/usr/bin/env python3
"""Claude Code file-access hardening hook.

Reads a Claude Code PreToolUse event from stdin and decides whether to
allow or deny Read / Write / Edit / MultiEdit / NotebookEdit / Grep /
Glob access based on policy files that live next to this script.

Policy order:
    1. If the tool is read-shaped (`Read`, `Grep`, `Glob`) AND the
       target matches an entry in allow-paths.txt, allow.
    2. Deny if the target is outside the workspace root (the project
       root, i.e. the parent of the `.claude/` directory this script
       lives in, not the event's `cwd`, which changes during a
       session).
    3. Deny if the target is **anywhere inside `.claude/`**
       (implicit protection of the hardening config itself).
       *Exceptions:*
         a) `deny-workspace-paths.txt` is always **readable** (so
            the agent can inspect the deny list it is subject to)
            and is **writable** while it has no active rules yet
            (the one-shot first-time-setup window). The first rule
            written closes the write exception; reads remain.
         b) `settings.json` is always **readable** (so the agent
            can inspect the active feature toggles, sandbox
            config, etc.). It is **never writable** from Claude
            Code's file tools — use `claude-sec configure` /
            `claude-sec update-paths`, or edit the file in an
            external editor.
    4. Deny if the target matches an entry in deny-workspace-paths.txt.
    5. Otherwise allow.

Path comparison. Steps that allow (1, 2 and the step-3 exceptions)
compare paths exactly. Steps that deny (the `.claude/` check in 3,
and 4) compare them after Unicode NFC normalization and case
folding, because macOS volumes usually ignore both: `.ENV` must hit
a `.env` rule and `.CLAUDE/` must hit `.claude/`. A mismatch can
therefore only turn into a deny. In steps 3 and 4 an existing
regular file with more than one hard link also counts as the file
it shares an inode with (any file under `.claude/` except
`worktrees/`, and deny entries that are files). Write-shaped tools
are denied on any existing regular file with more than one hard
link. A path that cannot be resolved is denied.

Note that allow-paths.txt grants **read-only** access. Write-shaped
tools (Write / Edit / MultiEdit / NotebookEdit) never consult that
list, so paths listed there can be read but not modified. The
allow-paths read-override applies to step 3 too: a workspace path
inside `.claude/` listed in allow-paths.txt remains readable, but
writes to it are still denied.

The implicit `.claude/` deny is the system-level lock on the
hardening config. Reads of `deny-workspace-paths.txt` and
`settings.json` are always permitted; everything else in
`.claude/` is fully sealed for Claude Code's file tools. The only
write the agent ever gets to perform inside `.claude/` is the
first-time population of `deny-workspace-paths.txt` while it is
empty.

Exit 0 with no output on allow. Emit a PreToolUse deny JSON object and
exit 0 on deny (Claude Code reads the decision from stdout).

Standard library only. Python 3.9+. macOS / Linux.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import unicodedata
from pathlib import Path
from typing import List

HARDENING_DIR = Path(__file__).resolve().parent
CLAUDE_DIR = HARDENING_DIR.parent  # the .claude/ root
# The workspace root is fixed by where the hardening template was
# installed. It is not taken from the event's `cwd`, because that
# field follows `cd` and worktree switches and would move the
# protected scope (and the base of relative policy entries).
PROJECT_ROOT = CLAUDE_DIR.parent
ALLOW_PATHS_FILE = HARDENING_DIR / "allow-paths.txt"
DENY_PATHS_FILE = HARDENING_DIR / "deny-workspace-paths.txt"
SETTINGS_FILE = CLAUDE_DIR / "settings.json"

# Tools we guard, and the tool_input key that carries the target path.
# NotebookEdit uses `notebook_path`; Grep and Glob use `path`; the
# rest use `file_path`. Tools matched by the hook (e.g. mcp__*) but
# not listed here pass through with no path check.
FILE_TOOLS = {
    "Read": "file_path",
    "Write": "file_path",
    "Edit": "file_path",
    "MultiEdit": "file_path",
    "NotebookEdit": "notebook_path",
    "Grep": "path",
    "Glob": "path",
}

# Search tools: `path` is optional and defaults to the session's
# current directory, and a relative `path` is relative to it. Here
# `cwd` is the directory being searched, so it is the right target;
# it never defines the workspace boundary.
SEARCH_TOOLS = {"Grep", "Glob"}

# Read-shaped tools, for which allow-paths.txt grants access. The
# write-shaped tools never consult the allowlist, so allowed entries
# are effectively read-only.
ALLOW_PATHS_TOOLS = {"Read", "Grep", "Glob"}

# Subdirectories of .claude/ not scanned for hard-link inodes (Claude
# Code worktrees hold whole checkouts).
INODE_SKIP_DIRS = {"worktrees"}

GLOB_CHARS = set("*?[{")



def _norm_for_compare(path: Path) -> str:
    return os.path.normpath(str(path))


def _loose(path: str) -> str:
    # Used only on the deny side: macOS volumes are usually case- and
    # normalization-insensitive, so `.ENV` and `.env` (or NFD and NFC
    # forms of a name) are the same file there.
    return unicodedata.normalize("NFC", path).casefold()


class PolicyError(Exception):
    """A policy file is missing or cannot be read."""


class ResolveError(Exception):
    """A path cannot be resolved to its real location."""


def _read_policy(path: Path) -> List[str]:
    # Fail closed: a missing or unreadable policy file is NOT the same
    # as a valid policy with no entries. A file with only comments /
    # blank lines is the valid "no entries" state.
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PolicyError(f"policy file {path.name} is missing")
    except (OSError, UnicodeDecodeError) as exc:
        raise PolicyError(
            f"policy file {path.name} cannot be read ({type(exc).__name__})"
        )
    entries: List[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        entries.append(line)
    return entries


def _resolve(entry: str, workspace: Path) -> Path:
    expanded = os.path.expanduser(entry)
    p = Path(expanded)
    if not p.is_absolute():
        p = workspace / p
    try:
        resolved = p.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        # Fail closed: a textual fallback could miss a symlink.
        raise ResolveError(f"cannot resolve {entry} ({type(exc).__name__})")
    # Newer Pythons return a symlink loop unresolved instead of
    # raising; a symlink left in the result means the same thing.
    for part in [resolved, *resolved.parents]:
        if part.is_symlink():
            raise ResolveError(f"cannot resolve {entry} (symlink loop)")
    return resolved


def _matches(target: Path, policy: Path, loose: bool = False) -> bool:
    """Strict path-boundary match.

    Returns True iff target == policy or target is a descendant of policy.
    Prevents prefix-bypass bugs like /tmp/foo matching /tmp/foobar.
    With `loose`, case and Unicode normalization are ignored (deny
    side only).
    """
    t = _norm_for_compare(target)
    p = _norm_for_compare(policy)
    if loose:
        t, p = _loose(t), _loose(p)
    if t == p:
        return True
    return t.startswith(p + os.sep)


def _hardlinked_file(path: Path):
    """os.stat result if path is an existing regular file with more
    than one hard link, else None."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
        return st
    return None


def _same_inode(st: os.stat_result, other: Path) -> bool:
    try:
        o = os.stat(other)
    except OSError:
        return False
    return (o.st_dev, o.st_ino) == (st.st_dev, st.st_ino)


def _links_into(st: os.stat_result, directory: Path) -> bool:
    """True if a regular file under `directory` has the inode of `st`."""
    for root, dirs, files in os.walk(directory):
        if Path(root) == directory:
            dirs[:] = [d for d in dirs if d not in INODE_SKIP_DIRS]
        for name in files:
            if _same_inode(st, Path(root) / name):
                return True
    return False


def _glob_base(pattern: str) -> str:
    """Leading part of a glob pattern before the first wildcard segment.

    `../../etc/*.conf` gives `../../etc`, so a pattern cannot reach
    outside the checked `path`. `**/*.py` gives an empty string.
    """
    parts: List[str] = []
    for part in pattern.split("/"):
        if GLOB_CHARS & set(part):
            break
        parts.append(part)
    if pattern.startswith("/") and parts and parts[0] == "":
        parts[0] = "/"
    return os.path.join(*parts) if parts else ""


def _deny(reason: str) -> None:
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }
    json.dump(payload, sys.stdout)
    sys.stdout.write("\n")
    sys.exit(0)


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        _deny("hardening hook received empty stdin")
        return 0
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        _deny("hardening hook received invalid JSON on stdin")
        return 0
    if not isinstance(event, dict):
        _deny("hardening hook expected a JSON object on stdin")
        return 0

    tool_name = event.get("tool_name") or ""
    path_key = FILE_TOOLS.get(tool_name)
    if path_key is None:
        # Unknown tool — including any mcp__* tool we don't model.
        # The matcher catches them; this script has no path to check.
        return 0

    # Fail closed on a malformed payload for a guarded tool: if we
    # cannot tell which path the tool targets, we cannot allow it.
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        _deny(f"{tool_name} denied: tool_input is missing or not an object")
        return 0
    workspace = _resolve(str(PROJECT_ROOT), PROJECT_ROOT)
    base = workspace
    file_path = tool_input.get(path_key)
    if tool_name in SEARCH_TOOLS:
        cwd = event.get("cwd")
        if not isinstance(cwd, str) or not cwd:
            _deny(f"{tool_name} denied: event cwd is missing or not a string")
            return 0
        base = _resolve(cwd, workspace)
        if file_path is None:
            file_path = cwd
        if tool_name == "Glob" and isinstance(file_path, str) and file_path:
            pattern = tool_input.get("pattern")
            if not isinstance(pattern, str) or not pattern:
                _deny(f"{tool_name} denied: tool_input.pattern is missing or not a string")
                return 0
            prefix = _glob_base(pattern)
            if prefix:
                file_path = os.path.join(file_path, prefix)
    if not isinstance(file_path, str) or not file_path:
        _deny(
            f"{tool_name} denied: tool_input.{path_key} is missing, "
            f"empty, or not a string"
        )
        return 0

    target = _resolve(file_path, base)
    claude_dir = _resolve(str(CLAUDE_DIR), workspace)
    target_in_claude = _matches(target, claude_dir, loose=True)
    linked = _hardlinked_file(target)

    try:
        allow_entries = _read_policy(ALLOW_PATHS_FILE)
        deny_entries = _read_policy(DENY_PATHS_FILE)
    except PolicyError as exc:
        _deny(
            f"{tool_name} denied: {exc}; the file-access policy cannot be "
            f"evaluated (target={target}). Reinstall or restore the file "
            f"from outside Claude Code."
        )
        return 0

    # 1. Allow if target matches an explicitly allowed path AND the
    #    tool is in the read-only allowlist. Write-shaped tools never
    #    short-circuit here, so allow-paths.txt entries are read-only.
    #    This intentionally runs before the implicit .claude/ deny so
    #    users can re-open a specific .claude/ subpath for reading
    #    without giving up the write protection.
    if tool_name in ALLOW_PATHS_TOOLS:
        for entry in allow_entries:
            if _matches(target, _resolve(entry, workspace)):
                return 0

    # 2. Deny if target is outside the workspace root.
    if not _matches(target, workspace):
        if tool_name in ALLOW_PATHS_TOOLS:
            scope = f"and is not in {ALLOW_PATHS_FILE.name}"
        else:
            scope = (
                f"and {ALLOW_PATHS_FILE.name} grants Read access only "
                f"({tool_name} is a write-shaped tool)"
            )
        _deny(
            f"{tool_name} denied: target path is outside the workspace root "
            f"{scope} (target={target}, workspace={workspace}, "
            f"policy={ALLOW_PATHS_FILE.name})"
        )
        return 0

    # A hard link to a file under .claude/ is treated as that file.
    if linked is not None and not target_in_claude and _links_into(linked, claude_dir):
        _deny(
            f"{tool_name} denied: target is a hard link to a file inside "
            f".claude/ (target={target}). The hardening config is "
            f"implicitly protected."
        )
        return 0

    # 3. Implicit deny on .claude/ — the hardening config itself is
    #    not editable. Two narrow read exceptions plus one narrow
    #    write exception:
    #      - deny-workspace-paths.txt is always readable and is
    #        writable while it has no active rules yet (the one-shot
    #        first-time-setup window);
    #      - settings.json is always readable, never writable.
    if target_in_claude:
        target_norm = _norm_for_compare(target)
        deny_file_norm = _norm_for_compare(
            _resolve(str(DENY_PATHS_FILE), workspace)
        )
        settings_file_norm = _norm_for_compare(
            _resolve(str(SETTINGS_FILE), workspace)
        )
        target_is_deny_file = target_norm == deny_file_norm
        target_is_settings_file = target_norm == settings_file_norm
        is_read_tool = tool_name in ALLOW_PATHS_TOOLS

        allowed_by_exception = False
        if is_read_tool and (target_is_deny_file or target_is_settings_file):
            allowed_by_exception = True
        elif target_is_deny_file and not deny_entries:
            # Write-shaped tool on deny-workspace-paths.txt while
            # the file has no active rules — one-shot setup window.
            allowed_by_exception = True

        if not allowed_by_exception:
            if target_is_deny_file:
                # Write attempt on deny-workspace-paths.txt after the
                # one-shot window has closed.
                _deny(
                    f"{tool_name} denied: target is "
                    f"{DENY_PATHS_FILE.name} but the file already has "
                    f"active rules. This file is writable only while "
                    f"it has no active rules (reads are always "
                    f"allowed). Clear the file from outside Claude "
                    f"Code to re-open the one-shot write window."
                )
            elif target_is_settings_file:
                # Write attempt on settings.json (never writable).
                _deny(
                    f"{tool_name} denied: target is "
                    f"{SETTINGS_FILE.name}. Settings.json is readable "
                    f"but never writable from inside Claude Code. Use "
                    f"`claude-sec configure` or `claude-sec "
                    f"update-paths` from a terminal, or edit the file "
                    f"directly in an external editor."
                )
            else:
                # Any other path inside .claude/.
                _deny(
                    f"{tool_name} denied: target is inside .claude/ "
                    f"(target={target}). The hardening config is "
                    f"implicitly protected. Only "
                    f"{DENY_PATHS_FILE.name} (read always, write "
                    f"while empty) and {SETTINGS_FILE.name} (read "
                    f"only) are reachable from Claude Code's file "
                    f"tools; every other .claude/ file is fully "
                    f"sealed."
                )
            return 0

    # 4. Deny if target matches a workspace deny entry (case- and
    #    normalization-insensitive, or a hard link to a denied file).
    for entry in deny_entries:
        policy = _resolve(entry, workspace)
        if _matches(target, policy, loose=True):
            _deny(
                f"{tool_name} denied: target matches deny entry "
                f"'{entry}' (target={target}, policy={DENY_PATHS_FILE.name})"
            )
            return 0
        if linked is not None and _same_inode(linked, policy):
            _deny(
                f"{tool_name} denied: target is a hard link to the file "
                f"of deny entry '{entry}' (target={target}, "
                f"policy={DENY_PATHS_FILE.name})"
            )
            return 0

    # Writing through a hard link also changes every other name of the
    # file, which this hook cannot see.
    if linked is not None and tool_name not in ALLOW_PATHS_TOOLS:
        _deny(
            f"{tool_name} denied: target has {linked.st_nlink} hard links "
            f"(target={target}); writing it would also change the other "
            f"links. Remove the extra links from outside Claude Code."
        )
        return 0

    # 5. Allow.
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ResolveError as exc:
        _deny(f"hardening hook denied: {exc}; the policy cannot be evaluated")
