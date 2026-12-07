# Instructions for Claude Code

This repository contains a **Claude Code hardening setup** that is
distributed as a template. End users install it into their projects
via the `claude-sec` script at the repo root; that script copies the
contents of `_claude/` into `.claude/` at the target project. The
underscore-prefixed name keeps the template from being auto-loaded
as active config while we are working on the tool itself.

The hardening scope is:

- `claude-sec` (the installer + configurator script at the repo
  root; provides `.`, `configure`, `scan`, `network`,
  `update-paths`, `guidance`, `update`, `version`, `doctor`, `run`,
  `self-install`)
- `release-signers` (SSH keys allowed to sign release tags)
- `_claude/settings.json` (the **security floor** —
  `claude-sec .` copies it to `.claude/settings.json` at install
  time. Holds only the core floor; optional features are added by
  `claude-sec configure`.)
- `_claude/hardening/*` (template hook scripts, policy files, and
  the `features/` directory that ships optional-feature snippets)
- `_claude/hardening/features/*.json` (optional-feature snippets
  that `claude-sec configure` merges into `.claude/settings.json` —
  native workspace boundary, security-guidance plugin, Bash review
  prompt, MCP audit prompt, home credential stores, credential
  environment variables)
- `_claude/hardening/features/README.md` (feature-file format +
  merge semantics)
- `_claude/skills/claude-sec-fill-deny-paths/SKILL.md` (looks
  for credential-shaped files and writes the agreed list to
  `claude-sec-deny-proposal.txt` at the project root;
  `claude-sec scan` adds it to `deny-workspace-paths.txt` after the
  user confirms)
- `_claude/skills/claude-sec-generate-security-guidance/SKILL.md`
  (drafts `claude-security-guidance.md` at the project root; gated
  on the `security-guidance` plugin being enabled)
- `tests/` (standard-library `unittest` suite for the hook and
  `claude-sec`; `test_e2e.py` runs only with `CLAUDE_SEC_E2E=1`)
- `README.md` (root)
- `CLAUDE.md` (this file)
- `claude-security-guidance.md` (root **of the consumer project**,
  **only if** the `claude-sec-generate-security-guidance` skill
  creates it; it does not live in this repo). This is a draft;
  `claude-sec guidance` installs it as
  `.claude/claude-security-guidance.md` after the user confirms it,
  which is where the plugin reads it.

When you edit anything under `_claude/` you are editing the
distributable template. Path references inside template files
(scripts, README, skill body) describe the **runtime** layout at the
consumer project (`.claude/...`), not the repo layout (`_claude/...`)
— do not rewrite those paths.

## Documentation invariants

Whenever you modify any of the files above, you **must** also update the
related documentation in the **same change**:

- If you change `_claude/settings.json`, update the **Settings
  reference** section of root [`README.md`](README.md) so that every
  parameter is documented (name, value, what it controls, why, status).
  Do not silently add, remove, or rename settings without updating that
  section. Mark experimental or version-dependent settings as
  `requires verification`.
- If you change anything under `_claude/hardening/`, update
  [`_claude/hardening/README.md`](_claude/hardening/README.md) to match
  the new hook behavior and policy semantics.
- If you change either skill under `_claude/skills/`, update the
  **First-time setup** section of root [`README.md`](README.md) so
  the user-facing description matches the actual skill flow.
- If you change the `claude-sec` script (subcommands, defaults,
  template-source resolution), update the **Installing into a
  project** section of root [`README.md`](README.md).
- If you change anything under `_claude/hardening/features/`,
  update the **Settings reference** entries that correspond to
  each toggle (so the user can tell what `claude-sec configure`
  adds) and `_claude/hardening/features/README.md` (which
  documents the file format and merge semantics).
- If you change the hook, the floor, a feature snippet or
  `claude-sec`, update or add the matching tests in `tests/` and run
  `python3 -m unittest discover -s tests`. Tests must not depend on
  the user's own settings or git configuration (temporary `HOME`,
  stand-in `claude`), and must not call the model unless
  `CLAUDE_SEC_E2E=1` is set. Update the **Tests** section of root
  `README.md` when the suite changes shape.
- If you change `CLAUDE.md` or root `README.md`, keep them consistent
  with each other and with the actual code.

## Policy order — preserve exactly

The file-access hook (`check-file-access.py`) MUST keep this
exact decision order:

1. If the tool is read-shaped (`Read`, `Grep`, `Glob`) **and** the
   target matches an entry in `allow-paths.txt`, **allow**. Write-shaped tools (`Write`, `Edit`,
   `MultiEdit`, `NotebookEdit`) MUST skip this step — `allow-paths.txt`
   is read-only.
2. **Deny** everything else outside the workspace
   (i.e. outside the project root, which is the parent of the
   `.claude/` directory the hook is installed in. Never derive the
   workspace from the PreToolUse event's `.cwd`, because it changes
   during a session).
3. **Deny** anything inside `.claude/` (implicit protection of the
   hardening config itself). **Exceptions:**
   - `deny-workspace-paths.txt` is **always readable** (so the
     agent can inspect the deny list it is subject to) and is
     **never writable** from inside Claude Code. The
     `claude-sec-fill-deny-paths` skill writes proposals to
     `claude-sec-deny-proposal.txt` at the project root instead,
     and `claude-sec scan` adds the entries the user confirms.
   - `settings.json` is **always readable** (so the agent can
     inspect feature toggles, sandbox config, etc.) and is
     **never writable** from inside Claude Code. Settings are
     written by `claude-sec configure` / `claude-sec
     update-paths`, or by the user editing the file directly
     outside Claude Code.
4. **Deny** configured paths inside the workspace
   (entries in `deny-workspace-paths.txt`).
5. **Allow** the remaining workspace paths.

Do not reorder, soften, or short-circuit these steps. In particular:

- Do not extend step 1 to write-shaped tools — that would let a
  single `allow-paths.txt` entry punch a hole through the workspace-
  write boundary, which is exactly what this rule was tightened to
  prevent.
- Do not widen the step-3 exceptions beyond the two named
  files. `deny-workspace-paths.txt` and `settings.json` are the
  only entries in `.claude/` reachable from Claude Code's file
  tools, and only for reading. Every other `.claude/` file must
  remain **unreadable AND unwritable** at all times — the agent
  uses `Bash` (or the user edits them manually) for those. Do not
  add a write exception for any `.claude/` file.
- Do not change the gating conditions:
  - `deny-workspace-paths.txt` — reads always allowed; **never**
    writable. Never restrict reads. Entries reach the file only
    through `claude-sec scan` (after the user confirms, including
    the skill's proposal) or the user's own edits outside Claude
    Code.
  - `settings.json` — reads always allowed; **never** writable.
    Do not add a write exception. Settings flow through
    `claude-sec configure` / `claude-sec update-paths` or
    out-of-session editing only.

If you add new policy layers, slot them in without weakening any
existing deny rule.

Path matching must stay asymmetric: the deny-side checks (the
`.claude/` check in step 3 and step 4) ignore case and Unicode
normalization, while the allow-side checks (step 1, step 2 and the
step-3 exceptions) stay exact. A path that cannot be resolved is a
deny. Hard links to files under `.claude/` or to denied files count
as those files, and write-shaped tools are denied on any file with
more than one hard link.

## Coding guidelines for the hook

- Keep the implementation **small and readable**.
- Use the **Python standard library only**. Do not introduce
  dependencies unless the user explicitly approves them.
- `check-file-access.sh` is a thin Bash wrapper. Its only
  responsibilities are (a) locating a Python interpreter on `PATH`
  and execing `check-file-access.py`, and (b) **failing closed**
  (emitting a deny JSON) if no interpreter is found. Do not put
  policy logic in this script. The lookup must only use absolute
  `PATH` entries outside the project, must not honor an environment
  override for the interpreter, and must start Python with `-I`.
- Handle missing or invalid input safely and fail closed. A missing
  or unreadable policy file is a deny, never an empty list (a file
  containing only comments / blank lines is the valid "no entries"
  state). Empty stdin, invalid JSON, a non-object `tool_input`, or a
  missing / non-string path field for a guarded tool are all denies.
- Denial messages must include the tool name, the target path, the
  matched policy file, and the matched entry where applicable. They
  must not leak file contents.
- Do not print anything on allow.

## Scope of changes

- Do **not** modify files outside the hardening scope unless the user
  explicitly asks. If a task requires changes elsewhere, surface that
  and ask first.
- Treat the default security posture as a floor, not a ceiling. Future
  updates should **extend** the tool (more checks, finer-grained
  policy, additional guarded tools) without weakening any existing
  default. In particular:
  - Do not flip `sandbox.enabled` to `false`.
  - Do not flip `sandbox.allowUnsandboxedCommands` to `true`.
  - Do not remove `WebFetch` / `WebSearch` from `permissions.deny`
    unless replaced with an equally strict control.
  - Network mode: the `"*"` entry in
    `sandbox.network.deniedDomains` is the `lock` mode and is not
    part of the floor template. `claude-sec .` must add it on a
    fresh install, so a new project never starts with network
    access, and an upgrade must keep the mode the project has.
    Only `claude-sec network` (and `configure`, which calls it) may
    add or remove that entry, and it must not touch any other
    entry. `allowlist` mode requires `strictAllowlist` in user or
    managed settings; claude-sec only reads those files and never
    writes them.
  - Do not switch `permissions.defaultMode` to `bypassPermissions`.
  - Do not change `permissions.disableBypassPermissionsMode` or
    `permissions.disableAutoMode` away from `"disable"`, and keep
    both keys inside the `permissions` object (their documented
    location).
    Bypass mode skips the entire `permissions` block and the
    file-access hook's effective enforcement; keeping it disabled is
    what makes the hardening defaults non-negotiable for this project.
  - Do not narrow the file-access PreToolUse matcher
    (`hooks.PreToolUse[0]`) so that it stops covering `Read`,
    `Write`, `Edit`, `MultiEdit`, `NotebookEdit`, `Grep`, or `Glob`.
  - The optional `prompt`-type PreToolUse entries for `mcp__.*`
    and `Bash` are added by `claude-sec configure` when the user
    opts in. They are **not** part of the security floor in
    `_claude/settings.json`, and they MUST stay defined only in
    `_claude/hardening/features/*.json`. Do not move them back
    into the floor template and do not add them to
    `.claude/settings.json` from anywhere except
    `claude-sec configure`. Skills may **read** these entries to
    see what the user enabled, but must not add, remove, or
    modify them.
  - Do not silently change either skill's step ordering, its
    precondition check, or its guardrails section. The skills are
    the user-facing contract for first-run setup; alterations
    must be paired with a docs sync in `README.md`.
  - `sandbox.filesystem.denyWrite` must keep the
    `./.claude/hardening` entry shipped in the template. It stops
    sandboxed `Bash` from rewriting the hook scripts and policy
    files, which Claude Code does not protect on its own.
  - The security guidance the plugin reads
    (`.claude/claude-security-guidance.md` and
    `.claude/claude-security-guidance.local.md`) is installed only
    by `claude-sec guidance`, after the user confirms the draft in a
    terminal. Do not add a file-access hook exception for these
    files and do not let the skill (or any agent tool) write them.
    When the plugin is enabled, both files must exist (empty if
    nothing was accepted) and be listed in
    `sandbox.filesystem.denyWrite`; `claude-sec configure` and
    `claude-sec guidance` add those two entries.
  - The floor's `Read(/**/<name>)` / `Edit(/**/<name>)` rules for
    common secret file names in `permissions.deny` must stay. Keep
    the leading `/` (project-root relative) and do not add patterns
    that also match shared templates such as `.env.example`.
  - The floor's `Edit(/**/...)` rules for files that run code
    outside the sandbox (`.git/hooks/**`, `.git/config`,
    `.mcp.json`, `.envrc`, `.vscode/**`, `.idea/**`) must stay, and
    `enableAllProjectMcpServers` must stay `false`.
  - `claude-sec scan` only appends entries to
    `deny-workspace-paths.txt` after the user confirms the list, and
    then runs `claude-sec update-paths`. It never removes entries.
    Entries from `claude-sec-deny-proposal.txt` must be shown
    marked as proposals, checked like `update-paths` checks the
    deny list (relative paths inside the project only, no
    wildcards, no `..`) and never added without the confirmation;
    the proposal file is deleted after it was read, and a symlinked
    proposal file is refused.
  - Apart from those entries, the template default and the
    home-credential-stores feature snippet (applied, and removed
    again on disable, by `claude-sec configure`),
    `sandbox.filesystem.denyRead` and `sandbox.filesystem.denyWrite`
    must only be written by `claude-sec update-paths`. Its merge
    is set-style: every active rule from
    `deny-workspace-paths.txt` is added to both arrays if it
    isn't already there, and **no existing entry is ever
    removed** (so user-added external entries like `~/.ssh/` are
    preserved across re-runs). The same run adds `Read(...)` /
    `Edit(...)` rules for each entry to `permissions.deny`, with the
    same set-style, never-remove merge; `WebFetch` and `WebSearch`
    stay in that list. Before writing anything it must refuse
    entries that do not mean the same thing to the hook, the
    sandbox and permission rules (wildcard or escape characters,
    `..` leaving the project, `.`, `/`, `~/`, `~user/`), write the
    normalized form, and also add the real path of an entry that
    goes through a symlink. Idempotent — running twice with
    the same input must leave the file byte-identical. Skills may
    read these keys but must not write to them.
  - `claude-sec configure` is the **only** sanctioned writer of
    `enabledPlugins` entries and of the optional `prompt`-type
    PreToolUse entries (Bash, `mcp__.*`). Its merge must remain
    idempotent: dict keys merge by name, hooks merge per hook (a
    snippet replaces only its own earlier hooks, found by the
    `claude-sec:` `statusMessage` marker or as the unmarked snippet
    hook, in groups with the same `matcher`), scalar arrays merge as
    a set. Do not change those semantics or duplicates and
    replacements will start happening on re-runs. Never replace or
    remove a hook claude-sec did not install, even when it shares a
    `matcher` with one that it did. Every hook in a feature snippet
    must carry a `statusMessage` starting with `claude-sec:`. It
    must read feature snippets and the floor from its own checkout,
    never from the project, and must refuse a patch that changes a
    floor value or reuses a floor hook matcher. Write
    settings through a randomly named temp file, never a fixed
    `settings.json.tmp`. Disabling a feature may only remove what
    its snippet adds: never a floor value or floor list item, never
    a hook entry that differs from the snippet's, and it must mirror
    the deny list again afterwards so no deny-list path is lost.
    `configure status` only reads.
  - `claude-sec .` must never delete an existing `.claude/`. On an
    existing directory it upgrades in place: back up first, keep
    `deny-workspace-paths.txt`, `allow-paths.txt` and files the
    template does not ship, and merge the previous `settings.json`
    into the floor so floor values win and no extra entry is lost.
    Only the floor's own hooks are dropped from the previous
    settings, one hook at a time: other hooks in the same group and
    groups that share a `matcher` with the floor stay.
  - `claude-sec update` must only move the checkout to a `vX.Y.Z`
    tag whose signature verifies against the `release-signers` file
    of the checkout that is already installed (copied before
    anything changes), with git signing settings passed on the
    command line rather than taken from the user's configuration.
    It must show the changes and ask first, refuse local changes,
    and never force-fetch tags. Following a branch stays an explicit
    `--branch` option.
  - `claude-sec doctor` only reads: it must not change any file in
    the project or the user's settings (the deny-list check runs
    the mirror on a temporary copy, the hook test uses paths that
    do not exist). Keep its floor check reading the floor template
    from the checkout, so a new floor value is checked without
    changing doctor.
  - `claude-sec run` must not start Claude Code when `doctor`
    fails unless the user passes `--force`. It passes only the
    variables in its built-in list plus names the user gives with
    `--keep` or `CLAUDE_SEC_RUN_KEEP`; never read extra names from
    the project and never print variable values.
  - Do not change the `.sh` wrapper's missing-Python behavior from
    "fail closed" to "fail open". A host without Python must not
    silently bypass the policy.
  - Do not remove `"onFailure": "block"` from the file-access hook
    entry and do not raise its `timeout` above a few tens of
    seconds. `onFailure` turns hook timeouts and other failures
    that `|| exit 2` cannot catch into a blocked tool call.
  - Do not drop the `|| exit 2` tail from the file-access hook
    command. It converts wrapper crashes, missing wrapper files,
    and a missing `bash` into a Claude Code hard-deny (exit code
    2). Without it a broken hook silently allows everything.
  - The `security-guidance@claude-plugins-official` plugin is
    optional and gated by `claude-sec configure`. If the user
    enables it, do not disable it in `enabledPlugins` from
    anywhere else (`claude-sec configure` disables it only when the
    user asks).

## Quick map

| Want to change… | Edit… | Then update… |
| --- | --- | --- |
| Security floor (sandbox / permissions / required hooks) | `_claude/settings.json` | Root `README.md` settings section |
| Add or modify an optional security feature | `_claude/hardening/features/<NN>-<name>.json` (and update `_claude/hardening/features/README.md` if the format changes) | Root `README.md` settings section (so the user can tell what each toggle adds) |
| Hook decision logic | `_claude/hardening/check-file-access.py` | `_claude/hardening/README.md` |
| Allowed external paths (template default) | `_claude/hardening/allow-paths.txt` | (no docs change required) |
| Denied workspace paths (template default) | `_claude/hardening/deny-workspace-paths.txt` | (no docs change required) |
| Wrapper invocation | `.sh` wrapper or `settings.json` hook command | `_claude/hardening/README.md` |
| Deny-paths skill (Phase 2 of first-run setup) | `_claude/skills/claude-sec-fill-deny-paths/SKILL.md` | Root `README.md` **First-time setup** section |
| Security-guidance skill (drafts `claude-security-guidance.md`) | `_claude/skills/claude-sec-generate-security-guidance/SKILL.md` | Root `README.md` **First-time setup** section |
| Installer / configurator behavior (subcommands, merge semantics) | `claude-sec` (and `_claude/hardening/features/README.md` if merge rules change) | Root `README.md` **Installing into a project** section |
| Tests | `tests/test_hook.py`, `tests/test_cli.py`, `tests/test_e2e.py` (helpers in `tests/helpers.py`) | Root `README.md` **Tests** section |
