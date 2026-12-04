# Claude Code file-access hardening hook

This directory contains a small, standard-library-only Python hook that
restricts which paths Claude Code's file tools (`Read`, `Write`, `Edit`,
`MultiEdit`, `NotebookEdit`) and search tools (`Grep`, `Glob`) are
allowed to touch in this project.

`.claude/settings.json` also registers two separate `"type":
"prompt"` PreToolUse hooks — one for `mcp__.*` (MCP tool review via
the `@hardener-audit-mcp` skill) and one for `Bash` (review whether
the shell command touches paths the file-access policy would
block). Those entries are documented in the root [`README.md`
settings reference](../../README.md#hookspretoolse1--mcp-review-prompt);
they are evaluated by Claude itself, not by these scripts.

It complements Claude Code's built-in sandboxing:

- **Sandboxing** restricts Bash and subprocess behavior (including
  filesystem and network reachability for `Bash` calls).
- **These hooks** protect the Claude Code file tools (`Read`, `Write`,
  `Edit`, `MultiEdit`, `NotebookEdit`, `Grep`, `Glob`), which run inside the agent
  itself and are not governed by the Bash sandbox.

Settings (sandbox, permissions, hook wiring) live in
[`../settings.json`](../settings.json) and are documented in the root
[`README.md`](../../README.md). This file documents only the hook
implementation and the path-policy behavior.

## Files

| File | Purpose |
| --- | --- |
| `check-file-access.py` | The PreToolUse hook (Python). Reads JSON from stdin and decides allow / deny. |
| `check-file-access.sh` | Thin Bash wrapper. Looks for Python (`python3`, `python`) in absolute `PATH` entries outside the project, runs it in isolated mode (`-I`), and **fails closed** if none is found. |
| `check-session-start.sh` | SessionStart hook. Pure bash; runs independent checks at session start: (a) is `deny-workspace-paths.txt` still empty? (b) with the `security-guidance` plugin enabled in `settings.json`: is a `claude-security-guidance.md` draft waiting at the project root for `claude-sec guidance`, or is `.claude/claude-security-guidance.md` missing or empty (and not declined, see `guidance-declined`)? Whichever check fails contributes a banner block; the blocks are combined into a single `hookSpecificOutput.additionalContext` payload that instructs Claude to display the banner(s) to the user on its first turn. Silent when all checks pass. Plain stdout from a SessionStart hook is captured as model context, not printed to the user, so the JSON-with-instruction pattern is what makes the banner actually visible. |
| `guidance-declined` | Marker written by `claude-sec guidance` when the user does not install a guidance draft (or keeps the guidance empty). It only silences the SessionStart reminder. |
| `features/` | Optional-feature snippets that `claude-sec configure` merges into `.claude/settings.json` (native workspace boundary, security-guidance plugin, Bash review prompt, MCP audit prompt, home credential stores). One snippet per `*.json` file; the `NN-` prefix controls the order they're presented to the user. The format and merge semantics are documented in [`features/README.md`](features/README.md). |
| `allow-paths.txt` | Paths that should be allowed for **Read only** even when the default policy would deny them. Use for external paths (caches, scratch dirs) and for re-allowing reads of workspace subpaths that `deny-workspace-paths.txt` would otherwise block. Write-shaped tools never consult this list. |
| `backups/` | Created by `claude-sec .` when it upgrades an existing `.claude/`: one `claude-<timestamp>.tar.gz` archive of the previous directory per upgrade. Covered by the same `.claude/` file-tool deny and sandbox `denyWrite` as the rest of this directory. |
| `deny-workspace-paths.txt` | Paths inside the workspace that Claude Code may not access. For reads, an entry in `allow-paths.txt` can override this; writes remain denied. |

## Policy order

For every Read / Write / Edit / MultiEdit / NotebookEdit / Grep /
Glob call the script evaluates the target path in this exact order.
The target is `tool_input.file_path`, `tool_input.notebook_path` for
`NotebookEdit`, or `tool_input.path` for `Grep` and `Glob`. For the
two search tools a missing `path` means the session's current
directory (the event's `cwd`), a relative `path` is resolved against
that directory, and for `Glob` the fixed part of `pattern` before
the first wildcard is appended (so `../../etc/*` is checked as
`<path>/../../etc`). This use of `cwd` only picks the directory
being searched; it never moves the workspace root.

1. **Allow** if the tool is read-shaped (`Read`, `Grep`, `Glob`)
   **and** the target matches an entry in `allow-paths.txt`.
2. **Deny** if the target is outside the workspace root. The
   workspace root is the project root, i.e. the parent of the
   `.claude/` directory this hook is installed in. It stays the same
   for the whole session and does not follow the `cwd` field of the
   PreToolUse event, which changes after `cd` or a worktree switch.
   Relative entries in both policy files are resolved against the
   same fixed root.
3. **Deny** if the target is **anywhere inside `.claude/`**
   (implicit protection of the hardening config).
   *Exceptions:*
   - `deny-workspace-paths.txt` is **always readable** (so the
     agent can inspect the deny list it is subject to) and is
     **writable while it has no active rules yet** (the one-shot
     first-time-setup window).
   - `settings.json` is **always readable** (so the agent can
     inspect the active feature toggles and sandbox config) but
     is **never writable** from Claude Code's file tools.

   See [Editing the policy files](#editing-the-policy-files)
   below.
4. **Deny** if the target matches an entry in `deny-workspace-paths.txt`.
5. Otherwise **allow**.

Before step 1 the script validates its inputs and fails closed.
Each of the following is a deny, never a silent allow:

- empty stdin, invalid JSON, or a JSON value that is not an object;
- a guarded tool whose `tool_input` is missing or not an object, or
  whose path field (`file_path` / `notebook_path`) is missing,
  empty, or not a string;
- `allow-paths.txt` or `deny-workspace-paths.txt` is missing or
  cannot be read / decoded as UTF-8.

A missing policy file is not treated as an empty policy. The
valid "no entries" state is a file that contains only comments and
blank lines (which is how both files ship in the template).

In short: allow specified paths first **for reads only**, then deny
everything else outside the workspace, then deny everything inside
`.claude/` (with one narrow exception for first-time setup), then
deny configured paths inside the workspace.

Recent Claude Code releases (2.1.336 tested) do not offer the
`Grep` and `Glob` tools; searches run through `Bash`, which the
sandbox covers. The matcher entries stay for releases and
configurations that still have them.

The hook sees only the directory a search starts in, not the files
the search then opens. `Grep` on `secrets/` is denied when
`secrets/` is on the deny list, but `Grep` on the project root is
allowed and can still match inside `secrets/`. The native
`Read(...)` deny rules that `claude-sec update-paths` writes cover
that case; see the root README.

`allow-paths.txt` grants **read-only** access. The write-shaped tools
(`Write`, `Edit`, `MultiEdit`, `NotebookEdit`) skip step 1 entirely,
so:

- An external path listed in `allow-paths.txt` can be read but **not
  written, edited, or modified**.
- A workspace path listed in both `allow-paths.txt` and
  `deny-workspace-paths.txt` (e.g. `secrets/public/`) can be read,
  but writes still hit the workspace-deny rule.

This is intentional: external paths are typically read-only inputs
(caches, configs), and re-opening a denied subdirectory for reads
is a much smaller concession than re-opening it for writes.

## Editing the policy files

The implicit `.claude/` deny at step 3 protects the hardening
config from the agent — Claude's built-in file tools cannot edit
`allow-paths.txt`, the hook scripts, the skills, or anything else
under `.claude/`. There are two narrow exceptions, split by file:

**`deny-workspace-paths.txt`** — read/write asymmetric:

- **Reads are always allowed**, regardless of whether the file
  has rules. The agent needs to be able to inspect the deny list
  it is subject to (and the `claude-sec-fill-deny-paths` skill's
  precondition check depends on this).
- **Writes are only allowed while the file has no active rules**
  (only blank lines and `#` comments). This lets the
  `claude-sec-fill-deny-paths` skill populate the deny list on a
  fresh project, and locks the file to writes the moment the
  first rule is added.

**`settings.json`** — read-only from inside Claude Code:

- **Reads are always allowed**, so the agent can see which
  features are enabled, what the sandbox config looks like,
  and which optional hooks are active (the
  `claude-sec-generate-security-guidance` skill's precondition
  check depends on this).
- **Writes are never allowed.** Settings are edited through
  `claude-sec configure` / `claude-sec update-paths` (which run
  outside the hook's reach as ordinary shell commands), or by
  opening the file in a regular editor outside Claude Code.

Everything else in `.claude/` is fully sealed from Claude Code's
file tools — neither readable nor writable. That's intentional:
it keeps the agent away from the surface that governs its own
restrictions.

The hook only guards Claude Code's file tools. Shell commands are
covered by the sandbox: `.claude/settings.json` ships
`sandbox.filesystem.denyWrite: ["./.claude/hardening"]`, so a
sandboxed `Bash` command cannot modify the hook scripts or the
policy files in this directory either. Claude Code protects the
settings files and `.claude/hooks`, `.claude/skills`,
`.claude/agents` and `.claude/commands` from sandboxed writes on
its own, but not `.claude/hardening/`, which is why the entry is
needed. Sandboxed commands can still read this directory.

To re-open `deny-workspace-paths.txt` for writing later, clear the
file from outside Claude Code (remove every active rule). Don't do
this casually — once the file is empty, the agent can rewrite the
workspace deny list at will until it adds at least one rule again.

## Adding allow paths

Edit `allow-paths.txt`. One path per line, with `#` comments and blank
lines ignored. **Entries here grant `Read` access only**; they do not
grant Write / Edit / MultiEdit / NotebookEdit. Use the file for two
purposes:

1. Whitelist reads of specific paths **outside** the workspace.
2. Re-allow reads of specific paths **inside** the workspace that
   `deny-workspace-paths.txt` would otherwise block.

```text
# allow-paths.txt
~/.cache/some-tool        # external cache dir, read-only
/tmp/project-inputs       # external scratch dir, read-only
secrets/public/           # workspace path: read allowed, writes still denied
```

- Absolute paths and `~` are recommended for external paths.
- Relative paths are resolved against the workspace root, which is the
  convenient form for re-allowing reads of workspace subpaths.
- A directory entry matches the directory and every descendant.
- A file entry matches only that exact file.
- For reads, entries here take precedence over `deny-workspace-paths.txt`.
- For writes, entries here have no effect; the deny still applies.
- External entries do not work when the optional native workspace
  boundary (`permissions.blockReadsOutsideWorkingDirectories`) is
  enabled: Claude Code blocks the read before this hook runs its
  allow step. Add the directory to
  `permissions.additionalDirectories` instead.

## Adding denied workspace paths

Edit `deny-workspace-paths.txt`. Same syntax as above.

```text
# deny-workspace-paths.txt
.env
secrets/
private/
```

- Relative paths are resolved against the workspace root.
- A directory entry blocks the directory and every descendant.
- A file entry blocks only that exact file.
- Concrete paths only. The hook compares paths literally, so a
  wildcard entry such as `*.pem` matches only a file with that
  literal name. `claude-sec update-paths` refuses entries with
  wildcard or escape characters (`* ? [ ] { } ! \`), entries that
  use `..` to leave the project, and `.`, `/`, `~/` or `~user/`
  entries. Name patterns belong in `permissions.deny`.

### How one entry is enforced

The deny list is the single source. The hook reads it on every
call; `claude-sec update-paths` copies it into the two other
mechanisms (one way, only when it is run):

| Entry | Hook (file tools) | `sandbox.filesystem.denyRead` / `denyWrite` (Bash) | `permissions.deny` (file tools) |
| --- | --- | --- | --- |
| `secrets/` | `<project>/secrets` and below | `secrets/` (relative to the project root) | `Read(/secrets)`, `Read(/secrets/**)`, `Edit(...)` likewise |
| `/opt/x` | `/opt/x` and below (also outside the project anyway) | `/opt/x` | `Read(//opt/x)`, ... |
| `~/x` | `$HOME/x` and below | `~/x` | `Read(~/x)`, ... |
| `link/` where `link` is a symlink to `real/` | resolves to `real/` | `link/` and `real/` | rules for both |

Differences that remain:

- Case and Unicode form: the hook ignores both on the deny side.
  How the sandbox matches on a case-insensitive macOS volume is
  `requires verification`.
- Hard links: only the hook checks them.
- Timing: a hook change is live at once; the sandbox and
  `permissions.deny` follow only after `update-paths`.

## Path normalization and matching

- `~` is expanded to the current user's home directory.
- `.` and `..` are resolved.
- Symlinks are resolved. Parts of a path that do not exist yet are
  kept as written. A path that cannot be resolved (for example a
  symlink loop) is **denied**; there is no textual fallback.
- Steps that **allow** compare paths exactly: the `allow-paths.txt`
  check (step 1), the workspace boundary (step 2) and the two
  step-3 exceptions (`deny-workspace-paths.txt`, `settings.json`).
- Steps that **deny** compare paths after Unicode NFC normalization
  and case folding: the `.claude/` check (step 3) and the deny list
  (step 4). macOS volumes usually ignore case and Unicode
  normalization, so `.ENV` must hit a `.env` rule and `.CLAUDE/`
  must hit `.claude/`. This is done on every OS without probing the
  filesystem; a mismatch can only produce a deny. The cost on a
  case-sensitive volume is that a different file such as `.ENV` is
  denied too when `.env` is listed.
- Hard links. An existing regular file with more than one hard link
  is checked by inode:
  - if it shares the inode with a file under `.claude/` (the
    `worktrees/` subdirectory is not scanned), it is treated as
    inside `.claude/` and denied;
  - if it shares the inode with a deny-list entry that is a file, it
    is denied as that entry. Files inside a denied **directory** are
    not compared (that would mean walking the directory on every
    call);
  - write-shaped tools are denied on it in any case, because writing
    one link changes all of them.
- Limits. A search (`Grep`, `Glob`) is checked by its starting
  directory only, so hard links under it are not inspected. The hook
  decides before the tool runs; a file or symlink swapped between
  the check and the tool call (TOCTOU) is not caught. Creating links
  or swapping files needs `Bash`, which the sandbox restricts
  (`denyRead` / `denyWrite`).
- Matching uses strict path boundaries: `/tmp/foo` does **not** match
  `/tmp/foobar`. A directory entry matches itself and any descendant
  separated by an OS path separator.

## Hook wiring

[`../settings.json`](../settings.json) registers one PreToolUse
hook command:

```json
"hooks": [
  { "type": "command",
    "command": "bash \"${CLAUDE_PROJECT_DIR}/.claude/hardening/check-file-access.sh\" || exit 2",
    "timeout": 30,
    "onFailure": "block" }
]
```

The script path is anchored with `${CLAUDE_PROJECT_DIR}` (the
project root Claude Code exports to hook commands), so the hook is
found even after the session's current directory changes. If the
variable is unset the path does not exist and the `|| exit 2` tail
below turns that into a deny.

The `|| exit 2` tail is a fail-closed safety net: if the wrapper
crashes, the script file is missing, or `bash` itself is not on
`PATH`, the shell falls through and exits `2`, which Claude Code
treats as a hard deny on the tool call. A broken hook never leaves
the file tools unguarded.

`|| exit 2` cannot cover a hook that Claude Code itself gives up on,
such as one that hits its timeout. For that case the entry sets
`"onFailure": "block"` (Claude Code 2.1.295 or newer): a timeout, a
command that cannot start, or any other hook failure blocks the tool
call. `"timeout": 30` keeps a hung hook from stalling the session
for the 600-second default.

### Handling missing Python

The `.sh` wrapper looks for a Python interpreter (`python3`, then
`python`) in the `PATH` entries. It skips relative entries (such as
`.`) and entries inside the project, so an interpreter planted in
the repository is never run, and there is no environment variable
that overrides the interpreter. Python is started in isolated mode
(`-I`), which ignores `PYTHONPATH` and other `PYTHON*` variables,
the user site directory, and the script's own directory on import
(a `json.py` dropped next to the hook is not loaded).

If no interpreter is found it **fails closed**: it emits a
PreToolUse deny JSON and exits 0. A host that wired up this hook
but has no Python cannot evaluate the policy via Python, so the
safer default is to refuse the call rather than silently allow it.

## Manual testing

Pipe a sample PreToolUse JSON payload into the wrapper. Allow
prints nothing and exits 0; deny prints a JSON object on stdout
and exits 0. The wrapper and the Python script are interchangeable
for testing — both honor the same input and produce the same output.

Set `WORKSPACE` to this project's root for the examples below. The
`cwd` field in the payloads is ignored by the hook, which always
uses the project root that contains `.claude/`.

```bash
WORKSPACE="$(pwd)"
```

**1. Reading a normal workspace file is allowed (no output).**

```bash
echo '{"tool_name":"Read","tool_input":{"file_path":"'"$WORKSPACE"'/README.md"},"cwd":"'"$WORKSPACE"'"}' \
  | bash .claude/hardening/check-file-access.sh
```

**2. Reading an external file such as `/etc/passwd` is denied.**

```bash
echo '{"tool_name":"Read","tool_input":{"file_path":"/etc/passwd"},"cwd":"'"$WORKSPACE"'"}' \
  | bash .claude/hardening/check-file-access.sh
```

**3. Reading an explicitly allowed external path is allowed.**

First add the path to `allow-paths.txt` (e.g. `/tmp/project-inputs`),
then:

```bash
mkdir -p /tmp/project-inputs && : > /tmp/project-inputs/data.txt
echo '{"tool_name":"Read","tool_input":{"file_path":"/tmp/project-inputs/data.txt"},"cwd":"'"$WORKSPACE"'"}' \
  | bash .claude/hardening/check-file-access.sh
```

**4. Writing a denied workspace path such as `.env` is denied.**

First add `.env` to `deny-workspace-paths.txt`, then:

```bash
echo '{"tool_name":"Write","tool_input":{"file_path":"'"$WORKSPACE"'/.env"},"cwd":"'"$WORKSPACE"'"}' \
  | bash .claude/hardening/check-file-access.sh
```

**5. Writing an explicitly allowed external path is *denied* (allow
is read-only).**

With `/tmp/project-inputs` in `allow-paths.txt`:

```bash
echo '{"tool_name":"Write","tool_input":{"file_path":"/tmp/project-inputs/data.txt"},"cwd":"'"$WORKSPACE"'"}' \
  | bash .claude/hardening/check-file-access.sh
```

The deny reason makes the read-only nature of `allow-paths.txt`
explicit, e.g. `Write denied: target path is outside the workspace
root and allow-paths.txt grants Read access only (Write is a
write-shaped tool) ...`.

**6. Writing `deny-workspace-paths.txt` works while it has no
active rules, then locks down.**

With a freshly installed template (`deny-workspace-paths.txt`
contains only comments):

```bash
# First write is allowed — empty deny list.
echo '{"tool_name":"Write","tool_input":{"file_path":"'"$WORKSPACE"'/.claude/hardening/deny-workspace-paths.txt"},"cwd":"'"$WORKSPACE"'"}' \
  | bash .claude/hardening/check-file-access.sh        # allow
```

Now add a rule and try the same call again:

```bash
echo "secrets/" >> .claude/hardening/deny-workspace-paths.txt
echo '{"tool_name":"Write","tool_input":{"file_path":"'"$WORKSPACE"'/.claude/hardening/deny-workspace-paths.txt"},"cwd":"'"$WORKSPACE"'"}' \
  | bash .claude/hardening/check-file-access.sh        # deny (.claude/ protection)
```

## Maintenance

- Whenever hook behavior or the policy files change, update this file.
- Whenever `.claude/settings.json` changes, update the root
  [`README.md`](../../README.md) settings section.
- Keep the script standard-library-only unless dependencies are
  explicitly approved.
- Future updates must extend the tool without weakening the default
  security posture (allow-by-default inside the workspace,
  deny-by-default outside).
