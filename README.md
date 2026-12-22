# claude-sec

**Practical security defaults for Claude Code.**

Claude Code can read files, run commands, and use tools on your machine.
`claude-sec` gives each project a repeatable security baseline: protect
selected files, control sandboxed network access, and check the setup
before you start coding.

**Install once. Set up each project. Start sessions with `claude-sec run`.**
You keep using Claude Code; the launcher checks the configuration and
filters inherited environment variables before handing over.

This reduces exposure; it cannot guarantee a safe session or secure code.

![claude-sec in use](static/claude-sec.gif)

## Why use it?

| You want to… | What claude-sec provides |
| --- | --- |
| Keep sensitive files out of the session | Permission rules for common secret filenames, plus a scan that proposes additional paths for you to block. Confirmed paths are also blocked for sandboxed commands. |
| Keep file tools focused on the project | A file-access hook that blocks access outside the project, with explicit read-only exceptions, and protects the hardening configuration. |
| Control shell and network access | Mandatory sandboxing for Bash, with no unsandboxed fallback. New projects start with sandboxed network access locked. |
| Check the setup before using it | `doctor` checks configuration, overrides, hooks, and sandbox availability. `run` performs those checks, stops on failures, and starts Claude Code with fewer inherited environment variables. |

**Start here:** [Quick start](#quick-start) · [Daily use](#daily-use) ·
[Network modes](#network-modes) · [Troubleshooting](#troubleshooting) ·
[Scope and limits](#scope-and-limits)

## Quick start

### Before you begin

- **macOS or Linux.** Windows hosts are not supported by this version.
- **Claude Code installed and authenticated.** Minimum version: **2.1.295**;
  the optional native workspace boundary needs **2.1.314+**.
- **Bash, Python 3, Git, and `ssh-keygen`** available in your terminal.
- **A working sandbox:** `sandbox-exec` on macOS; `bubblewrap` and `socat`
  on Linux. `claude-sec doctor` checks availability.

Run the following commands in your **terminal**. Slash commands shown
later under [First-time setup](#first-time-setup) go inside Claude Code.

### 1. Install claude-sec once

Clone the tool, verify the newest release tag, and add its command to your
PATH:

```bash
git clone https://github.com/ComposableSecurity/claude-sec "$HOME/.claude-sec"
cd "$HOME/.claude-sec"

claude_sec_release="$(git tag -l 'v*' --sort=-v:refname | head -n 1)"
git -c gpg.format=ssh -c gpg.ssh.allowedSignersFile=release-signers \
    verify-tag "$claude_sec_release" &&
    git checkout "$claude_sec_release" &&
    ./claude-sec self-install

export PATH="$HOME/.local/bin:$PATH"
```

Continue only if signature verification and installation succeed. On your
first install, confirm the key in [`release-signers`](release-signers)
through a trusted maintainer channel: checking a signature against a key
in the same download does not establish who owns that key.
[Release verification and upgrades](#installing-into-a-project) explains
how subsequent updates use the key you already trust.

Add the `export PATH=...` line to `~/.zshrc` or `~/.bashrc` to keep the
command available in new terminals. Keep the cloned directory:
`self-install` creates a symlink to it.

### 2. Set up your project

Replace `/path/to/your-project` with the project you want Claude Code to
work on. Run this from its root directory:

```bash
cd /path/to/your-project
claude-sec .
```

The installer creates `.claude/` with the baseline protections, called the
**security floor**. If `.claude/` already exists, it asks before upgrading,
backs it up, preserves your policy lists and extra files, and merges
settings with the security floor taking precedence.

It then offers two steps. **Accept both for your first setup:**

1. **Configure optional layers.** Each prompt explains the feature and its
   trade-offs. Use the table below to decide.
2. **Scan for sensitive paths.** Review the proposed list and confirm the
   paths to protect. The scan uses names and locations, without reading
   file contents. It updates the deny list and applies its rules to file
   tools and sandboxed commands.

| Configuration choice | A useful starting point |
| --- | --- |
| Native workspace boundary | Enable for projects that do not need file-tool access to external folders. Requires Claude Code 2.1.314+. |
| Home credential stores | Enable to hide common stores such as `~/.ssh` and `~/.aws` from sandboxed commands. Authenticated commands that need them may stop working. |
| Credential environment variables | Enable to remove listed tokens from sandboxed commands. This complements the environment filtering in `claude-sec run`. |
| Security-guidance plugin | Optional. Enable for model-based review of code changes, then follow [project guidance setup](#step-4--claude-sec-generate-security-guidance-and-claude-sec-guidance-optional). |
| Bash and MCP review prompts | Optional extra model-based checks. Their decisions can be wrong; the sandbox and permission rules remain essential. |
| Network mode | Keep `lock` to start. Choose another [network mode](#network-modes) when the project needs remote access. |

You can revisit these choices with `claude-sec configure` and re-run the
scan with `claude-sec scan`. Both run in your terminal at the project root.

### 3. Check and start Claude Code

From the same project directory:

```bash
claude-sec doctor
claude-sec run
```

`doctor` prints `ok`, `warn`, or `FAIL` for its checks. Resolve failures
and review warnings. `run` repeats the check automatically, stops if it
fails, then launches Claude Code with a filtered environment. Use `run`
as your normal way to start a session.

```mermaid
flowchart TD
    R["claude-sec run"] --> D{"doctor checks pass?"}
    D -->|Yes| E["Filter inherited environment"]
    E --> C["Start Claude Code"]
    D -->|No| F["Stop and report failures"]
    F --> U["You fix the reported issue"]
    U --> R
```

This is the default launch flow. Warnings do not stop launch;
`--force` explicitly skips the stop on failed checks.

**Your first session is ready.** Try a normal task, such as asking Claude
to explain a source file. Expect attempts to read protected files or use
the locked network to be blocked. For an optional AI-assisted review of
sensitive filenames or project-specific review guidance, see
[First-time setup](#first-time-setup).

## Daily use

Run terminal commands from the root of the project you are working on.

| When you want to… | Run |
| --- | --- |
| Start a coding session | `claude-sec run` |
| Resume a Claude Code session | `claude-sec run -- --resume` |
| Inspect the configuration without starting Claude Code | `claude-sec doctor` |
| Protect newly added secret files | `claude-sec scan` |
| Revisit optional features | `claude-sec configure` |
| See which optional features are enabled | `claude-sec configure status` |
| Check current network access | `claude-sec network status` |
| Apply deny-list entries you added by hand | `claude-sec update-paths` |

To update the tool and then this project's installed configuration:

```bash
claude-sec update
claude-sec .
claude-sec doctor
```

`claude-sec update` updates the cloned tool. Apply the new configuration
with `claude-sec .` in each project you want to upgrade, then restart
Claude Code. See the [upgrade details](#installing-into-a-project) for
backup and merge behavior.

### Network modes

Network modes control **Bash and sandboxed subprocesses**. Claude Code
still connects to its model provider. `WebFetch` and `WebSearch` remain
denied by the security floor in every mode.

| Mode | What to expect |
| --- | --- |
| `lock` | Default for a fresh project. Sandboxed commands cannot reach network hosts, including package registries and Git remotes. |
| `ask` | Hosts already allowed by settings are reachable; other hosts normally trigger an approval prompt. An active trusted `strictAllowlist` can still refuse them. |
| `allowlist` | Only hosts allowed in trusted user or managed settings are reachable. Requires `sandbox.network.strictAllowlist: true` there. |

For example, when you need to download dependencies from inside Claude
Code and want to review requests for new hosts:

```bash
claude-sec network status
claude-sec network ask
claude-sec run
```

End any existing Claude Code session before starting the new one. To lock
sandboxed network access again, run `claude-sec network lock` and start a
new session.

In `ask` mode, review existing allowed hosts with `network status`:
project and local settings can already allow destinations. Approved hosts
can receive data as well as serve downloads.
[Network isolation limits](#network-isolation-limits) includes a strict
allowlist example and the exact settings sources that claude-sec checks.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| `claude-sec: command not found` | Add `export PATH="$HOME/.local/bin:$PATH"` to your shell configuration, or use `"$HOME/.claude-sec/claude-sec"` in place of `claude-sec`. |
| No `.claude/settings.json` in this project | Check your current directory and run `claude-sec .` at the project root. |
| `doctor` reports an old Claude Code version | Update Claude Code to a supported version, then run `doctor` again. |
| `doctor` reports a sandbox failure | On Linux, check `bubblewrap`, `socat`, and whether the host permits a bubblewrap sandbox. On macOS, check `sandbox-exec`. The report identifies the failing check. |
| A package download or Git fetch is blocked | Check `claude-sec network status`. Use the network mode appropriate for your project, or run the operation yourself in a separate terminal. |
| `gh`, cloud CLIs, or authenticated package commands cannot find credentials | `run` filters inherited variables, and the optional credential layers restrict sandboxed commands further. Run the authenticated operation yourself in a separate terminal. See [environment details](#starting-claude-code) if the session needs a specific variable. |
| Claude cannot read or edit a protected file | Check `.claude/hardening/deny-workspace-paths.txt` and the permission rules. Edit sensitive files yourself in a separate terminal. Removing a deny-list line alone does not remove rules already copied into settings. |
| Claude cannot read an external folder | The file-access hook restricts file tools to the project. Read-only exceptions and the optional native boundary interact; see [path policy](_claude/hardening/README.md) and the [boundary trade-off](#permissionsblockreadsoutsideworkingdirectories--permissionsblockwritesoutsideworkingdirectories-optional). |
| `doctor` reports settings that weaken the security floor | Review the named local, user, or managed settings. Reapply the project floor with `claude-sec .` if needed; conflicting settings in other sources need to be resolved there. |

## Scope and limits

The controls cover different parts of a Claude Code session:

| Part of the session | What applies |
| --- | --- |
| Built-in file tools: `Read`, `Write`, `Edit`, `MultiEdit`, `NotebookEdit`, `Grep`, `Glob` | File-access hook and native permission rules; optional native workspace boundary where supported. |
| Bash and sandboxed subprocesses | Claude Code's OS sandbox, network rules, mirrored deny paths, and optional credential restrictions. |
| Hooks, MCP servers, plugins, and other helpers | These can run with your user access outside the Bash sandbox. Review and trust what you enable. Optional model-based review prompts do not create an OS boundary. |

Keep these limits in mind:

- **Sandboxed shell reads are broader than file-tool reads.** Shell
  commands can read outside the project unless a sandbox rule blocks the
  path. Enable the home-credential layer and add other sensitive paths you
  need to protect.
- **Environment filtering preserves some secrets by design.** `run` keeps
  `ANTHROPIC_*`, `CLAUDE_*`, proxy variables, and other names in its
  built-in list, plus anything you explicitly keep. See
  [Starting Claude Code](#starting-claude-code).
- **The scanner finds sensitive-looking paths.** It does not inspect
  contents for embedded credentials or guarantee every secret is found.
- **Model-based reviews can miss problems.** The optional Bash/MCP prompts
  and security-guidance plugin supplement enforced controls.
- **`doctor` checks the setup, not every possible action.** Command-line
  options and managed settings delivered through sources it does not
  inspect can change effective behavior. Hardening also cannot prevent
  every harmful change to files the agent is allowed to edit.

## First-time setup

The quick start applies the baseline and offers the deterministic scan
before your first session. The two skills below are optional additions.
The skills draft proposals; you review and apply them in your terminal.

| Where to run it | Command | Result |
| --- | --- | --- |
| **Inside Claude Code** | `/claude-sec-fill-deny-paths` | Uses filenames and locations to suggest sensitive paths the deterministic scan may miss. Writes `claude-sec-deny-proposal.txt` at the project root. |
| **In your terminal** | `claude-sec scan` | Shows its findings and any proposed paths. After your confirmation, adds paths to the deny list and mirrors the rules into settings. |
| **Inside Claude Code**, with the guidance plugin enabled | `/claude-sec-generate-security-guidance` | Reads project documentation, asks for missing context, and writes a draft `claude-security-guidance.md` at the project root. |
| **In your terminal** | `claude-sec guidance` | Shows the guidance draft and installs it into `.claude/` only after your confirmation. |

The deny-path proposal has no effect until you confirm it with `scan`.
The guidance plugin reads the installed file, so a draft at the project
root does not change its reviews.

<details>
<summary>Detailed setup: optional features, policy paths, and guidance</summary>

### Step 1 — `claude-sec configure`

Run this in a terminal at the project root. It walks each optional
layer, shows whether it is currently on, and asks y/n:

- the native workspace boundary
  (`permissions.blockReadsOutsideWorkingDirectories` /
  `blockWritesOutsideWorkingDirectories`, Claude Code 2.1.314 or
  newer; skipped on older releases)
- the `security-guidance@claude-plugins-official` plugin
- the Bash review prompt (`hooks.PreToolUse[Bash]`)
- the MCP audit prompt (`hooks.PreToolUse[mcp__.*]`)
- home credential stores in `sandbox.filesystem.denyRead`
  (recommended, so the prompt defaults to yes)
- credential environment variables in
  `sandbox.credentials.envVars` (recommended)

and then asks for the [network mode](#network-modes) (`lock`, `ask`
or `allowlist`).

For a feature that is off, "yes" merges it into
`.claude/settings.json`. For a feature that is on, the question is
whether to keep it, and "no" disables it. For a `partial` feature
(part of it missing, or a hook entry of it changed by hand) you are
asked whether to apply it again, which replaces a changed hook
entry, or to disable it; both default to no, and then nothing
changes. The merge is idempotent:
re-running with the same answers changes nothing. The prompt hooks
carry a `statusMessage` starting with `claude-sec:`, which is how
claude-sec finds its own hooks: enabling a feature again replaces
only those, and hooks of your own with the same `matcher` (for
example another `Bash` hook) are never replaced or removed.

`claude-sec configure status` lists the features and their state,
and `claude-sec configure enable <feature>` or `disable <feature>`
changes one without the walk-through. Disabling removes only what
the feature's snippet adds, and never a value the security floor
sets:

- a setting such as `blockReadsOutsideWorkingDirectories` only if
  it still has the snippet's value;
- the snippet's list items, such as the home credential paths in
  `sandbox.filesystem.denyRead`; the deny list is mirrored again
  right after (as `update-paths` does), so paths that
  `deny-workspace-paths.txt` lists stay protected;
- a prompt hook only if it is identical to the snippet's hook. A
  claude-sec hook that was changed by hand is kept, with a warning
  (`enable` would replace it); hooks of your own are not touched;
- the plugin's `enabledPlugins` entry. The guidance files and their
  `denyWrite` entries stay.

If any step fails, the previous `settings.json` is restored.

### Step 2 — `/claude-sec-fill-deny-paths` in Claude Code

Open Claude Code in the project and run the
`/claude-sec-fill-deny-paths` skill. It will:

1. Read the current deny list, so it does not propose paths that
   are already covered.
2. Walk the workspace for credential- and secret-shaped files
   (`.env`, `.env.*`, `secrets/`, `*.pem`, cloud-creds JSON,
   SSH/PGP keys, DB dumps, configuration that is likely to hold
   credentials, anything in `.gitignore` that looks
   credential-shaped, …) and present a candidate list. It judges
   by name and location and does not open the files.
3. Ask you to keep / remove / add entries.
4. Write the confirmed list to `claude-sec-deny-proposal.txt` at
   the project root, as concrete relative paths (no wildcards, no
   `..`), replacing an earlier proposal.
5. Tell you that the entries are not in force yet and that the
   next step is to run `claude-sec scan` in a terminal.

`claude-sec scan` then lists the proposal next to its own findings,
adds what you confirm to `.claude/hardening/deny-workspace-paths.txt`,
deletes the proposal file and runs `update-paths`. The agent never
writes the deny list: the file-access hook keeps it read-only for
Claude Code's file tools, and the sandbox keeps `.claude/hardening`
read-only for `Bash`. The proposal file is outside `.claude/`, so
anything in the project could change it; `scan` therefore shows
every entry before you confirm, and an entry can only add a path to
the deny list. The skill can be run again at any time.

### Step 3 — `claude-sec update-paths`

`claude-sec scan` runs this step for you. Run it yourself after you
edit `.claude/hardening/deny-workspace-paths.txt` by hand:

```bash
claude-sec update-paths
```

This mirrors every active rule from
`.claude/hardening/deny-workspace-paths.txt` into both
`sandbox.filesystem.denyRead` and `sandbox.filesystem.denyWrite`
in `.claude/settings.json`. The result: Bash and any other
sandboxed subprocess sees the same path restrictions that
Claude Code's file tools do.

It also adds native permission rules for each entry to
`permissions.deny`: `Read(<p>)`, `Read(<p>/**)`, `Edit(<p>)` and
`Edit(<p>/**)`. Claude Code applies `Read` deny rules to `Grep` and
`Glob` as well, so a search started from the project root cannot
return matches from a denied file, which the hook alone cannot
prevent (it only sees the directory a search starts in). Paths are
translated to permission-rule syntax: a relative entry such as
`secrets/` becomes `/secrets` (relative to the project root), an
absolute `/opt/x` becomes `//opt/x`, and `~/x` stays as is.

Entries are checked first, because the same line is read by three
mechanisms that understand paths differently (the hook compares
literal paths, the sandbox has platform-dependent glob support,
permission rules use gitignore-style globs). `update-paths` stops
without changing `settings.json`, and lists the offending lines,
if an entry:

- contains wildcard or escape characters (`* ? [ ] { } ! \`); name
  patterns belong in `permissions.deny`, where the floor already
  covers common secret names;
- uses `..` to leave the project, or contains `..` in an absolute
  or `~/` path;
- is `.`, `/` or `~/`, or a `~user/` path.

Accepted entries are written in normalized form (`./a/./b/` becomes
`a/b/`). If an entry goes through a symlink, its real path is added
as well (relative inside the project, absolute outside), because
the hook resolves symlinks but the sandbox and permission rules
match the path as written.

The merge is **set-style** — it only adds rules that aren't
already present and never removes anything. That means it's
safe to re-run after editing `deny-workspace-paths.txt` (e.g.
if the file was cleared and refilled), and it's also safe to
hand-edit `sandbox.filesystem.denyRead` / `denyWrite` or
`permissions.deny` to add external sensitive paths like `~/.ssh/`
or `~/.aws/credentials`
— those entries survive every subsequent `update-paths` run.

### Step 4 — `/claude-sec-generate-security-guidance` and `claude-sec guidance` (optional)

Only relevant if you enabled the `security-guidance` plugin in
Step 1. The plugin reads its project guidance from
`.claude/claude-security-guidance.md` (and
`.claude/claude-security-guidance.local.md`). That text is added
to every review prompt, so it can also tell the reviewer what to
ignore. For that reason the model only drafts it and a person
installs it:

- When `claude-sec configure` enables the plugin, it creates both
  files empty and adds them to `sandbox.filesystem.denyWrite`. The
  file-access hook already keeps Claude Code's file tools out of
  `.claude/`, so neither the agent nor a sandboxed shell command
  can create or change the guidance.
- The skill writes a draft at the project root, where the plugin
  does not read it.
- `claude-sec guidance`, run by you in a terminal, shows the draft
  and installs it only after you confirm. If you decline, the
  installed file stays as it was (empty if new), the draft stays
  for editing, and the SessionStart reminder stops.

Open Claude Code and run `/claude-sec-generate-security-guidance`.
It will:

1. Refuse with a clear message if the plugin isn't enabled in
   `.claude/settings.json`, and tell you to run
   `claude-sec configure` first.
2. Read the project's own docs (README, `SECURITY.md`,
   `CONTRIBUTING.md`, `docs/`, `architecture/`, dependency
   manifests for stack identification, and optionally a docs /
   website URL you paste in).
3. Run an industry / stack interview (Web2 SaaS, Fintech, Web3 /
   DeFi, Crypto libs / wallets, AI / agentic, Infra / DevOps,
   Healthcare, Mobile, Embedded / IoT, …) when the repo doesn't
   provide enough context.
4. Draft a tailored `claude-security-guidance.md` at the
   project root: "What this project is", "Stack", "Threat
   model" (adversaries / goals / protected assets), "Trust
   boundaries", and a "Review checklist" pulled from a matching
   industry seed.
5. Show you the draft and apply your edits before saving it at
   the project root.
6. Tell you to run `claude-sec guidance` in a terminal.

Then run:

```bash
claude-sec guidance
```

It prints the draft (control characters are shown, not passed to
the terminal) and, if something is already installed, the diff
against it, and asks whether to install it. After you confirm,
the plugin loads the file as additional context for every
model-backed review. To change the guidance later, run the skill
again for a new draft, then `claude-sec guidance`.

</details>


## Command reference

All commands below run in your terminal. Project commands use the current
directory as the project root.

| Command | Purpose |
| --- | --- |
| `claude-sec .` | Install or upgrade the security floor; offer optional configuration and a path scan. |
| `claude-sec configure` | Walk through optional features and choose a network mode. |
| `claude-sec configure status` | List optional features as `on`, `off`, or `partial`; change nothing. |
| `claude-sec configure enable <feature>` / `disable <feature>` | Change one feature, such as `home-credentials`. |
| `claude-sec scan` | Propose sensitive paths and apply the ones you confirm. Also reviews an optional skill proposal. |
| `claude-sec update-paths` | Mirror the deny list into sandbox and permission rules. Adds rules; never removes existing ones. |
| `claude-sec network [status\|lock\|ask\|allowlist]` | Inspect or change sandboxed network access for the next session. |
| `claude-sec guidance` | Review and install the guidance skill's draft. |
| `claude-sec doctor` | Read-only checks; exits with status 1 if any check fails. |
| `claude-sec run [--keep NAME]... [-- <claude arguments>]` | Check the project and launch Claude Code with a filtered environment. `--force` allows launch despite failed checks. |
| `claude-sec update` | Review changes and update the checkout to the newest verified release. |
| `claude-sec version` | Show the checkout's release or commit and tag-verification status. |
| `claude-sec self-install` | Symlink the command into `~/.local/bin`, or `CLAUDE_SEC_BIN_DIR` if set. |
| `claude-sec help` | Show CLI usage. |

## Installing into a project

For the first install, follow [Quick start](#quick-start). These details
explain release trust and what happens to an existing `.claude/` directory.

<details>
<summary>Release verification, updates, backups, and settings merges</summary>

Releases are annotated tags `vX.Y.Z` signed with an SSH key listed
in `release-signers` at the repo root. On the first install, check
that the key in that file is the one the maintainers publish before
you trust it; the `verify-tag` line above only proves that the tag
matches the file it ships with. After that, `claude-sec update`:

1. fetches the release tags (a tag that was moved on the remote
   makes the fetch fail);
2. verifies the newest tag with the `release-signers` file of the
   version you already have, not the one being installed, so a
   pushed tag cannot bring its own key;
3. shows the commits and changed files and asks before it checks
   the tag out.

It refuses an unsigned tag, a tag signed by an unknown key, and a
checkout with local changes. A new signing key is added in a
release signed with the current key. `claude-sec update --branch`
follows the current branch instead, without a signature check, for
people working on claude-sec itself. A project only gets the new
template when you run `claude-sec .` in it.

Running `claude-sec .` in a project that already has `.claude/`
upgrades it in place instead of replacing it:

1. The whole `.claude/` directory (except `worktrees/` and earlier
   backups) is archived to
   `.claude/hardening/backups/claude-<timestamp>.tar.gz` before
   anything changes.
2. The template files are copied over it. Files the template does
   not ship, such as `settings.local.json`, other skills or
   worktrees, are left alone.
3. `deny-workspace-paths.txt` and `allow-paths.txt` are put back as
   they were, so the project's policy is not reset.
4. The previous `settings.json` is merged into the new security
   floor: every key the floor sets gets the floor value, arrays such
   as `permissions.deny` and `sandbox.filesystem.denyRead` keep the
   previous entries plus the floor ones, and keys the floor does not
   set (enabled plugins, optional prompt hooks, the native workspace
   boundary, ...) are kept. Old copies of this tool's own hooks
   (the floor's hook scripts) are replaced by the current ones; your
   own hooks are kept, also when they share a group or a `matcher`
   with them.

To see what changed, extract the backup somewhere and compare it
with `.claude/`. Upgrading needs `python3`.

</details>

### Checking a project

<details>
<summary>What doctor checks and what it cannot see</summary>


`claude-sec doctor` changes nothing; it prints `ok`, `warn` or `FAIL`
for each check and exits 1 if anything failed, so it can run in CI:

- **tools:** the Claude Code version against the minimum, `python3`,
  and whether the claude-sec checkout is a signed release;
- **settings:** every value of the security floor is in
  `.claude/settings.json`, and no other source weakens it:
  `.claude/settings.local.json` and managed settings must not change
  a floor value; none of these files, nor `~/.claude/settings.json`,
  may set `disableAllHooks`, `bypassPermissions` or
  `enableAllProjectMcpServers`, or allow a whole tool
  (`"Bash"`, `"Bash(*)"`, `"WebFetch"`, ...);
- **installed files:** the hook scripts and skills in `.claude/`
  match this claude-sec version (otherwise run `claude-sec .`);
- **deny list:** its entries pass the `update-paths` checks and are
  all mirrored into `sandbox.filesystem` and `permissions.deny`;
- **file-access hook:** the installed hook is run with a few
  synthetic tool calls (a write to `.claude/settings.json`, a read
  outside the project and a read of a deny-list entry must be
  denied; a read of a project file must be allowed);
- **sandbox:** on Linux, bubblewrap and socat are installed and
  bubblewrap can create a sandbox (it cannot, for example, when
  `kernel.apparmor_restrict_unprivileged_userns` blocks it); on
  macOS, `sandbox-exec` exists. With `failIfUnavailable`, Claude
  Code refuses to run `Bash` without a working sandbox;
- **state:** network mode, enabled features, partial features and
  a deny-list proposal or guidance draft waiting for review.

Settings delivered as managed settings other than the files listed
in [Network modes](#network-modes), and options given on the
`claude` command line, are not seen.

</details>

### Starting Claude Code

<details>
<summary>Environment variables, extra arguments, and direct launches</summary>


`claude-sec run` starts Claude Code in the current project after two
steps:

1. It runs `claude-sec doctor` and prints its warnings and failures.
   If a check fails, it stops without starting Claude Code;
   `--force` starts it anyway.
2. It starts `claude` with only these environment variables:
   `PATH`, `HOME`, `USER`, `LOGNAME`, `SHELL`, `TERM`, `COLORTERM`,
   `TERM_PROGRAM`, `TERM_PROGRAM_VERSION`, `LANG`, `LANGUAGE`,
   `LC_*`, `TZ`, `TMPDIR`, `XDG_*`, `NO_COLOR`, `EDITOR`, `VISUAL`,
   `ANTHROPIC_*`, `CLAUDE_*`, the proxy variables (`HTTP_PROXY`,
   `HTTPS_PROXY`, `NO_PROXY` and their lower-case forms) and
   `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE`, `SSL_CERT_DIR`. Every
   other variable (cloud and registry tokens, `SSH_AUTH_SOCK`,
   `NODE_OPTIONS`, ...) is dropped, and the names, never the
   values, are printed. Claude Code and every command it starts
   then cannot see them.

Pass another variable with `--keep NAME` (repeatable) or list names
in `CLAUDE_SEC_RUN_KEEP` in your shell profile. The list is not read
from the project, so a repository cannot widen it. Arguments after
`--` go to `claude` unchanged, for example
`claude-sec run -- --resume`. Once Claude Code runs, `claude-sec`
is no longer involved. Starting `claude` directly still works; it
just skips both steps.

</details>

## Settings reference

The exact values, scope, and rationale for the security floor and optional features.

<details>
<summary>All sandbox, permission, plugin, and hook settings</summary>


This section documents every parameter used in `.claude/settings.json`.

### `sandbox.enabled`

- **Value:** `true`
- **Controls:** Enables Claude Code's built-in sandbox for `Bash` and
  subprocess execution.
- **Why:** Default-on sandboxing is the foundation of this hardening
  setup. Combined with `sandbox.allowUnsandboxedCommands: false` and
  `sandbox.failIfUnavailable: true`, it forces all shell-level work
  through the sandbox or stops the session.

### `sandbox.failIfUnavailable`

- **Value:** `true`
- **Controls:** Whether Claude Code should refuse to run when the
  sandbox is requested but unavailable on the host (e.g. unsupported
  OS, missing kernel features).
- **Why:** Default fail-closed. If the sandbox cannot start, the
  hardening setup loses its foundation; aborting is safer than
  silently degrading to unsandboxed execution.

### `sandbox.autoAllowBashIfSandboxed`

- **Value:** `false`
- **Controls:** Whether `Bash` calls auto-allow themselves when they
  run inside the sandbox.
- **Why:** Default off. The sandbox restricts what a Bash call can do,
  but it does not decide whether the call itself is desirable.
  Requiring an explicit per-call permission prompt keeps a human in
  the loop for every shell action.

### `sandbox.excludedCommands`

- **Value:** `[]`
- **Controls:** Commands that should bypass the sandbox even when it
  is enabled.
- **Why:** Empty by default. Adding commands here weakens the security
  posture; do so only with a clear reason.

### `sandbox.allowUnsandboxedCommands`

- **Value:** `false`
- **Controls:** Whether Claude Code is allowed to run commands outside
  the sandbox.
- **Why:** Prevents falling back to unsandboxed execution. Without
  this, `sandbox.enabled: true` can be effectively bypassed.

### `sandbox.enableWeakerNestedSandbox`

- **Value:** `false`
- **Controls:** Allows a weaker fallback sandbox when running inside
  an already-sandboxed environment (e.g. a container or nested VM).
- **Why:** Default off. Opting into a weaker sandbox is precisely what
  we are trying to prevent; the outer environment may already be
  weaker than expected.

### `sandbox.enableWeakerNetworkIsolation`

- **Value:** `false`
- **Controls:** Permits a weaker network-isolation mode on hosts where
  the full mode is unavailable.
- **Why:** Default off. Combined with `failIfUnavailable: true`, the
  hook either gets the strong network isolation it expects or refuses
  to run.

### `sandbox.filesystem.allowRead` / `sandbox.filesystem.denyRead`

- **Default values:** `[]` / `[]`
- **Controls:** Read scope visible to sandboxed processes (Bash and
  any other subprocess launched through the sandbox). `allowRead`
  is the read allowlist; `denyRead` carves holes out of it. Both
  ship empty in the template. `claude-sec update-paths` adds the
  workspace deny list (mirrored from `deny-workspace-paths.txt`).
- **Added by `claude-sec configure` (optional, recommended):** the
  "Home credential stores" feature adds `~/.ssh`, `~/.aws`,
  `~/.azure`, `~/.config/gcloud`, `~/.gnupg`, `~/.kube`,
  `~/.docker/config.json`, `~/.netrc`, `~/.npmrc`, `~/.pypirc` and
  `~/.git-credentials` to `denyRead`. The sandbox reads the whole
  filesystem by default, so without these entries a sandboxed
  `cat ~/.aws/credentials` works. Trade-off: sandboxed git over
  SSH, `aws`, `az`, `gcloud`, `kubectl` and authenticated `npm` /
  `pip` stop working. Status: `requires verification` for entries
  whose path does not exist on the host.
- **Why:** Leaving `allowRead` empty defers to the sandbox's own
  default read scope rather than asserting a workspace-wide
  allowlist that could mask a narrower default. Extending
  `denyRead` afterwards layers in paths the project itself ships
  (workspace secrets) and host-level paths the user does not want
  the sandbox to touch (`~/.ssh/`, `~/.aws/credentials`, etc.).
  This is the **sandbox-layer** equivalent of the file-access
  hook's `deny-workspace-paths.txt`; they protect different
  channels and are both needed.

### `sandbox.filesystem.allowWrite` / `sandbox.filesystem.denyWrite`

- **Default values:** `[]` / `["./.claude/hardening"]`
- **Controls:** Write scope visible to sandboxed processes.
  `allowWrite` is the write allowlist; `denyWrite` carves holes
  out of it. `allowWrite` ships empty. `denyWrite` ships with
  `./.claude/hardening` (relative to the project root);
  `claude-sec update-paths` extends it with the workspace deny
  paths (mirrored from `deny-workspace-paths.txt`) and leaves
  external sensitive paths out by default.
- **Why `./.claude/hardening`:** that directory holds the hook
  scripts and the policy files. Claude Code's built-in sandbox
  protection covers the settings files and `.claude/hooks`,
  `.claude/skills`, `.claude/agents` and `.claude/commands`, but
  not other `.claude/` subdirectories, so without this entry a
  sandboxed `Bash` command could rewrite the hook (which then runs
  outside the sandbox) or clear the deny list. Only this directory
  is listed, not all of `.claude/`, so `git` and build commands
  keep working inside worktrees under `.claude/worktrees/`.
- **Why (other entries):** Same rationale as the read-side keys, but for writes.
  External sensitive paths are deliberately not added to
  `denyWrite` by default because that would block legitimate
  shell operations (e.g. `ssh-keygen` writing to `~/.ssh/`).

### `sandbox.credentials.envVars`

- **Value:** not set in the template.
- **Added by `claude-sec configure` (optional, recommended):** the
  "Credential environment variables" feature adds
  `{ "name": "<VAR>", "mode": "deny" }` for `AWS_ACCESS_KEY_ID`,
  `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`,
  `AZURE_CLIENT_SECRET`, `GOOGLE_APPLICATION_CREDENTIALS`,
  `GITHUB_TOKEN`, `GH_TOKEN`, `GITLAB_TOKEN`, `NPM_TOKEN`,
  `NODE_AUTH_TOKEN`, `TWINE_PASSWORD`, `ANTHROPIC_API_KEY`,
  `OPENAI_API_KEY` and `HF_TOKEN`.
- **Controls:** Environment variables that sandboxed commands do
  not get. `deny` unsets the variable for `Bash` and the processes
  it starts; Claude Code itself keeps it. (Claude Code also has a
  `mask` mode that shows a placeholder and puts the real value back
  in its network proxy; it needs allowed hosts and works as `deny`
  on macOS, so claude-sec does not use it.)
- **Why:** Sandboxed commands inherit the environment Claude Code
  was started from, so without these entries `env` or `printenv`
  shows your tokens to the agent, which can then copy them into
  files, commits or tool calls. `DATABASE_URL` and similar names are
  left out on purpose, because they often point at a local
  development database. Trade-off: sandboxed `gh`, `aws`, `az` or
  `npm publish` with a token stop finding it; run those yourself
  outside Claude Code, or remove the entry you need.

### `sandbox.network.allowedDomains`

- **Value:** `[]`
- **Controls:** Allowlist of network destinations the sandbox may
  reach.
- **Why:** Empty by default. While `deniedDomains` contains `"*"`,
  entries here have **no effect**: a denied domain stays blocked even
  when an `allowedDomains` entry matches it. To let sandboxed
  commands reach a host, `"*"` has to be removed from
  `deniedDomains` first. Without it, a host that is not listed here
  makes Claude Code ask you for approval; to refuse such hosts
  without asking, set `sandbox.network.strictAllowlist` (see
  [Network isolation limits](#network-isolation-limits)).

### `sandbox.network.deniedDomains`

- **Value:** `[]` in the template. `claude-sec .` adds `"*"` on a
  fresh install (network mode `lock`); `claude-sec network`
  adds or removes only that entry (see
  [Network modes](#network-modes)).
- **Controls:** Denylist of network destinations for sandboxed
  commands. A bare `"*"` means deny-all. This is stated in the
  settings schema that ships inside Claude Code ("Unlike
  allowedDomains, a bare "*" is accepted here (deny-all)"; checked in
  2.1.294 to 2.1.336), not in the public docs. An entry may carry a
  `:port` suffix (`"*:22"` denies port 22 only).
- **Why:** New projects deny everything. A deny entry wins over
  every allow entry from any settings source, so with `"*"` no host
  is reachable from sandboxed commands and Claude Code does not ask.
  `"*"` is not part of the security floor itself, so that the user
  can choose a different network mode; an upgrade keeps the mode
  the project already has.

### `sandbox.network.allowUnixSockets`

- **Value:** `[]`
- **Controls:** Allowlist of Unix domain sockets reachable from the
  sandbox.
- **Why:** Deny by default. Add only the sockets a project needs
  (e.g. a local Docker socket).

### `sandbox.network.allowAllUnixSockets`

- **Value:** `false`
- **Controls:** Whether to expose every Unix domain socket to
  sandboxed processes.
- **Why:** Default off. Prefer the narrow allowlist in
  `allowUnixSockets`.

### `sandbox.network.allowLocalBinding`

- **Value:** `false`
- **Controls:** Whether sandboxed processes may bind local ports.
- **Why:** Default deny. Prevents the agent from silently spinning up
  listening services.

### `sandbox.network.allowMachLookup`

- **Value:** `[]`
- **Controls:** macOS-specific Mach service names the sandbox may
  look up.
- **Why:** Empty by default. Only relevant on macOS; add names only
  if a tool needs to talk to a specific system service. Ignored on
  Linux.

### `permissions.disableBypassPermissionsMode`

- **Value:** `"disable"`
- **Controls:** Disables Claude Code's "bypass permissions" mode (the
  one normally reached via `--dangerously-skip-permissions` or the
  in-app permission switcher), so it cannot be selected for this
  project.
- **Why:** Bypass mode skips the entire `permissions` block — including
  the `WebFetch` / `WebSearch` denies and the file-access hook's
  effective enforcement. Disabling it locks in the hardening defaults
  so a user cannot turn the safety rails off with a single keystroke.
  This is a project-scoped lockout; it should be set in the project
  `.claude/settings.json` that ships with the hardening setup.
  The key must live inside the `permissions` object, which is its
  documented location. A top-level `disableBypassPermissionsMode` is
  not a documented setting and must not be relied on.

### `permissions.disableAutoMode`

- **Value:** `"disable"`
- **Controls:** Removes Claude Code's `auto` permission mode from the
  mode cycle, so it cannot be selected for this project.
- **Why:** In `auto` mode a classifier model, not the user, approves
  or blocks tool calls, including writes to protected paths. That
  replaces the human-in-the-loop permission prompts this setup relies
  on with a model-side decision, so it is disabled alongside bypass
  mode.

### `permissions.defaultMode`

- **Value:** `"default"`
- **Controls:** The base permission mode Claude Code starts in.
- **Why:** Explicitly avoids `bypassPermissions`. Using the default mode
  keeps the per-tool allow / ask / deny rules in force.

### `permissions.allow`

- **Value:** `[]`
- **Controls:** Tools / patterns Claude Code may use without asking.
- **Why:** Empty by default. Add narrow entries only when you have
  decided a tool is always safe in this project.

### `permissions.ask`

- **Value:** `[]`
- **Controls:** Tools / patterns Claude Code must prompt the user about.
- **Why:** Reserved for future hardening; left empty initially.

### `permissions.deny`

- **Value:** `WebFetch`, `WebSearch`, and `Read(/**/<name>)` plus
  `Edit(/**/<name>)` for each of these names: `.env`, `.env.local`,
  `.env.*.local`, `.env.production`, `.env.staging`, `*.pem`,
  `*.key`, `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, `*.kdbx`,
  `id_rsa`, `id_dsa`, `id_ecdsa`, `id_ed25519`, `.netrc`, `.npmrc`,
  `.pypirc`, `.htpasswd`, `*.tfstate`, `*.tfstate.backup`,
  `credentials.json`, `service-account*.json`. Also `Edit(...)` only
  for files that make other programs run code: `/**/.git/hooks/**`,
  `/**/.git/config`, `/**/.mcp.json`, `/**/.envrc`, `/**/.vscode/**`
  and `/**/.idea/**`.
- **Controls:** Tools / patterns Claude Code must refuse.
- **Why:** `WebFetch` and `WebSearch` reach out to the network from the
  agent itself, bypassing the Bash sandbox. They are denied here as part
  of the defensive default. The name rules protect secret files from
  the first session on, including files created later, without
  waiting for the deny list. A leading `/` makes the pattern relative
  to the project root, so `/**/.env` matches `.env` in every
  directory of the project whatever the current directory is (a
  plain `**/.env` is relative to the current directory and misses
  files above it). `.env.*` is deliberately not listed: deny rules
  have no exceptions, and it would also block `.env.example`. Deny
  rules cannot be overridden by allow rules; to read such a file,
  remove the rule from `.claude/settings.json` outside Claude Code.
  The `Edit(...)`-only rules cover files that run code outside the
  sandbox: git hooks and `git config` (for example `core.fsmonitor`
  or `core.hooksPath`) run on ordinary git commands, `.mcp.json`
  starts MCP servers in the next session, direnv runs `.envrc` when
  you enter the directory, and editor settings can start tasks or
  tools when the folder is opened. The sandbox already keeps `Bash`
  from writing most of them; without these rules the file tools
  would only ask before writing. Reading stays allowed. Edit these
  files yourself, outside Claude Code.
- **Added by `claude-sec update-paths`:** `Read(...)` and `Edit(...)`
  rules for every entry in `deny-workspace-paths.txt` (see
  [Step 3](#step-3--claude-sec-update-paths)). Claude Code applies
  `Read` deny rules to `Grep` and `Glob` too, and merges these rules
  into the sandbox configuration.

### `permissions.blockReadsOutsideWorkingDirectories` / `permissions.blockWritesOutsideWorkingDirectories` (optional)

- **Value:** `true` / `true`, added by `claude-sec configure`
  (feature `05-native-workspace-boundary.json`). Not part of the
  security floor.
- **Controls:** Claude Code's built-in workspace boundary. The read
  key denies `Read` (and `Grep`, `Glob`, `LSP` where those tools
  exist) outside the project and its additional directories; the
  write key does the same for `Write`, `Edit` and `NotebookEdit`.
  Neither key covers shell commands, MCP tools or hook programs;
  shell commands are covered by the sandbox.
- **Why:** The same boundary as step 2 of the file-access hook,
  enforced by Claude Code itself. The two do not replace each
  other: the hook never returns an allow decision, so a call must
  pass both. The hook keeps covering `.claude/`, the workspace deny
  list and older Claude Code releases.
- **Trade-off:** external read-only entries in `allow-paths.txt`
  stop working. Claude Code blocks the read before the hook can
  allow it, and a `Read(...)` allow rule does not lift the block
  (tested with Claude Code 2.1.336). To read such a path, add its
  directory to `permissions.additionalDirectories`; note that
  sandboxed `Bash` can then also write there, while the hook still
  keeps it read-only for the file tools.
- **Status:** requires Claude Code 2.1.314 or newer (the read key
  alone exists since 2.1.257). `claude-sec configure` skips the
  feature on older releases.

### `enableAllProjectMcpServers`

- **Value:** `false`
- **Controls:** Whether Claude Code starts every MCP server listed in
  the project's `.mcp.json` without asking.
- **Why:** A cloned repository can ship its own `.mcp.json`. With
  `false`, Claude Code asks before it starts each of those servers.
  `claude-sec doctor` also flags `true` in local, user and managed
  settings.

### `enabledPlugins`

- **Value:** `{}` in the template. `claude-sec configure` (feature
  `10-security-guidance-plugin.json`) adds
  `"security-guidance@claude-plugins-official": true` when you
  enable the plugin.
- **Controls:** Plugins from configured Claude Code marketplaces that
  should be enabled for this project.
- **Why:** `security-guidance@claude-plugins-official` is Anthropic's
  official security-guidance plugin. With it enabled, Claude Code
  automatically reviews code changes for security issues during normal
  edits (the plugin contributes the review hooks/skills; this entry
  just turns it on). It complements the local hardening — the
  `.claude/hardening/` hook stops the agent from touching unsafe
  *paths*, while this plugin reviews the *content* of changes the
  agent makes inside the allowed scope.

### `hooks.SessionStart[0]` — first-time-setup nudge

- **Matcher:** `"startup|resume"`
- **Hook:**
  ```json
  [ { "type": "command",
      "command": "bash \"${CLAUDE_PROJECT_DIR}/.claude/hardening/check-session-start.sh\"" } ]
  ```
- **Controls:** Runs once at session start. Runs independent
  checks and emits banner(s) for whichever fail; silent when all
  pass:
  1. **Deny-list populated?** If
     `.claude/hardening/deny-workspace-paths.txt` has no active
     rules yet, asks Claude to greet the user and recommend
     `claude-sec scan` (or `/claude-sec-fill-deny-paths`). If
     `claude-sec-deny-proposal.txt` is at the project root, asks
     Claude to tell the user to add it with `claude-sec scan`.
  2. **Security guidance installed (when the plugin is on)?**
     If the `security-guidance@claude-plugins-official` plugin is
     enabled in `.claude/settings.json`:
     - and a `claude-security-guidance.md` draft is at the project
       root, asks Claude to tell the user to review and install it
       with `claude-sec guidance`;
     - otherwise, if `.claude/claude-security-guidance.md` is
       missing or empty and the user has not declined it in
       `claude-sec guidance` (marker
       `.claude/hardening/guidance-declined`), asks Claude to
       recommend `/claude-sec-generate-security-guidance`.

  Both banners are concatenated into a single
  `additionalContext` payload when both checks fire, with the
  instruction to ask about the deny-paths skill first
  (recommended) and remind the user that the
  guidance-generation skill is available afterwards.

### `hooks.PreToolUse[0]` — file-access hook

- **Matcher:** `"Read|Write|Edit|MultiEdit|NotebookEdit|Grep|Glob"`
- **Hook:**
  ```json
  [ { "type": "command",
      "command": "bash \"${CLAUDE_PROJECT_DIR}/.claude/hardening/check-file-access.sh\" || exit 2",
      "timeout": 30,
      "onFailure": "block" } ]
  ```
- **Controls:** Intercepts every built-in file-tool call and
  decides allow or deny against the policy: the workspace deny
  list (`deny-workspace-paths.txt`), the read-only allow list
  (`allow-paths.txt`), and an implicit deny on `.claude/` once
  setup is sealed. The workspace root is the project root (the
  parent of `.claude/`), not the session's current directory. The
  command uses `${CLAUDE_PROJECT_DIR}` so the hook is found no matter
  which directory the session has moved to. See
  [`_claude/hardening/README.md`](_claude/hardening/README.md) for
  the full policy semantics.
- **`timeout` / `onFailure`:** `onFailure: "block"` makes any hook
  failure (timeout, a command that cannot start, a non-zero exit
  other than 2) block the tool call instead of letting it through.
  `timeout: 30` caps a hung hook at 30 seconds instead of the
  600-second default. Status: `onFailure` requires Claude Code
  2.1.295 or newer. Older releases (tested with 2.1.294) ignore the
  unknown `onFailure` key and load the rest of the file, so the hook
  still runs, but a timeout or a hook that cannot start does not
  block the tool call.

### `hooks.PreToolUse` — MCP review prompt (optional)

- **Added by:** `claude-sec configure` (feature
  `30-mcp-review-prompt.json`). Not part of the security floor.
- **Matcher:** `"mcp__.*"`
- **Hook type:** `"prompt"`, with `statusMessage`
  `"claude-sec: MCP tool audit"` (shown while the hook runs; also
  how `claude-sec configure` recognises its own hook)
- **Controls:** Before any MCP tool call, asks Claude to audit the
  tool — identify it, classify it as safe or dangerous using the
  `/security-review` skill, refuse and surface a prompt when
  dangerous, or remember an approval and proceed when safe. The
  decision is made model-side, not by an external script.
- **Audit criteria for "dangerous":** the tool can read/write/move
  files outside the workspace, reach blocked network destinations,
  execute arbitrary code or shell commands, or access secrets,
  credentials, tokens, or environment variables. Approved tools
  are remembered per session so the same audit isn't repeated.
- **⚠ Warning — this is AI guarding AI:** the audit is performed
  by Claude reviewing Claude's own intended action. It is
  **non-deterministic** and cannot be relied on as a 100%
  effective control. Use it as **defense-in-depth alongside**
  the deterministic file-access hook and sandbox, not as a
  substitute for them.

### `hooks.PreToolUse` — Bash review prompt (optional)

- **Added by:** `claude-sec configure` (feature
  `20-bash-review-prompt.json`). Not part of the security floor.
- **Matcher:** `"Bash"`
- **Hook type:** `"prompt"`, with `statusMessage`
  `"claude-sec: Bash file-access review"` (shown while the hook
  runs; also how `claude-sec configure` recognises its own hook)
- **Controls:** Before every Bash command, asks Claude to inspect
  the command line for paths that the file-access policy would
  block (outside-workspace or deny-listed) — including indirect
  references like redirections, pipelines, and tools that consume
  paths as arguments (`cat`, `cp`, `rm`, `tar`, `sed -i`, etc.).
  If the command touches a sensitive path, Claude surfaces a
  permission prompt naming the path and the operation; otherwise
  it proceeds.
- **⚠ Warning — this is AI guarding AI:** the review is performed
  by Claude reviewing Claude's own intended action. It is
  **non-deterministic** and cannot be relied on as a 100%
  effective control. Use it as **defense-in-depth alongside**
  the deterministic file-access hook and sandbox, not as a
  substitute for them.

</details>

## Network isolation limits

<details>
<summary>Network scope, trusted allowlists, and mode implementation</summary>


The network settings above apply to sandboxed commands only: `Bash`
and the processes it starts. They do not cover:

- the built-in `WebFetch` and `WebSearch` tools, which follow
  permission rules only (both are denied in `permissions.deny`);
- command hooks, local MCP servers, plugins and their monitors, mods,
  LSP servers and helpers such as `apiKeyHelper` or the status line
  command, which run with your full access.

The same holds for environment variables:
[`sandbox.credentials.envVars`](#sandboxcredentialsenvvars) hides
them from sandboxed commands only. Hooks, MCP servers and plugins
still get the full environment Claude Code was started from, so
start Claude Code from a shell that does not hold secrets the
session does not need.

`sandbox.network.strictAllowlist: true` makes the sandbox refuse
hosts outside the allowlist without asking. Claude Code reads it only
from user settings (`~/.claude/settings.json`), managed settings and
a `--settings` file; in a project's `.claude/settings.json` or
`.claude/settings.local.json` it has no effect. While it is active,
`allowedDomains` entries and `WebFetch(domain:...)` allow rules from
project and local settings are ignored as well, so the allowed
domains have to be listed in the same trusted source, for example:

```json
{
  "sandbox": {
    "network": {
      "strictAllowlist": true,
      "allowedDomains": ["registry.npmjs.org", "pypi.org"]
    }
  }
}
```

This only matters once `"*"` is removed from `deniedDomains`.

### Network mode implementation


`claude-sec network` shows and switches how sandboxed commands may
use the network:

| Mode | What claude-sec sets | Behavior |
| --- | --- | --- |
| `lock` (fresh install) | `"*"` in `sandbox.network.deniedDomains` | No host is reachable; Claude Code does not ask. Overrides every allow entry, including hosts approved earlier, so it also works as a kill switch. |
| `ask` | removes only `"*"` | A host that is not allowed makes Claude Code ask you. "Yes" allows it for the session, "Yes, and don't ask again" saves a `WebFetch(domain:...)` allow rule to `.claude/settings.local.json`. |
| `allowlist` | removes only `"*"` | Only hosts allowed in your user or managed settings are reachable; others are refused without asking. Needs `sandbox.network.strictAllowlist: true` in `~/.claude/settings.json` or managed settings (see above); claude-sec checks for it and never writes those files. |

```bash
claude-sec network status        # current mode, strictAllowlist source, allowed hosts
claude-sec network lock          # or: ask, allowlist
```

`claude-sec configure` asks for the mode at the end. It suggests
`allowlist` when `strictAllowlist` is set and `lock` otherwise. Other
entries in `deniedDomains` and `allowedDomains` are never touched. A
change takes effect in the next Claude Code session.

Things to keep in mind:

- In `ask` mode, `allowedDomains` entries and `WebFetch(domain:...)`
  allow rules in the project's `.claude/settings.json` and
  `.claude/settings.local.json` are allowed without asking, so a
  repository can ship its own entries. `claude-sec network status`
  lists them.
- Frequent prompts invite approving without reading, and an approved
  host can itself carry data out (for example a code hosting site).
- claude-sec detects `strictAllowlist` in `~/.claude/settings.json`,
  `/etc/claude-code/managed-settings.json` and
  `/Library/Application Support/ClaudeCode/managed-settings.json`.
  Managed settings delivered another way (drop-in directory, MDM,
  server-managed) are not seen, so `status` may report `ask` where
  Claude Code actually enforces the allowlist.
- The bare `WebFetch` rule in `permissions.deny` does not affect these
  modes: only `WebFetch(domain:...)` rules feed the sandbox domain
  lists.

</details>

## Hook behavior and path policy

The path-policy semantics, the contents of `allow-paths.txt` and
`deny-workspace-paths.txt`, and the manual test recipes live in
[`.claude/hardening/README.md`](_claude/hardening/README.md). Look
there when changing hook behavior or policy files.

## Tests

The tests use only the Python standard library. Run them from the
repository root:

```bash
python3 -m unittest discover -s tests
```

- `tests/test_hook.py` feeds the file-access hook PreToolUse events
  in a temporary project: the policy order, the `.claude/` read
  exceptions, case and Unicode handling, symlinks, hard links,
  malformed input and the wrapper's interpreter lookup.
- `tests/test_cli.py` runs `claude-sec` in temporary projects with
  a temporary `HOME` and a stand-in `claude`: install and upgrade,
  `configure`, `update-paths`, `scan`, `network`, `doctor`, `run`,
  and `update` against a local repository with throwaway signing
  keys (needs `git` and `ssh-keygen`).
- `tests/test_e2e.py` starts the real Claude Code and checks on disk
  that blocked writes did not happen and that blocked reads did not
  reach the model. It calls the model, so it only runs with
  `CLAUDE_SEC_E2E=1` and a logged-in `claude`.

## Maintenance

- When you change behavior, update or add the tests in `tests/` in
  the same change.
- When you change `.claude/settings.json`, update the **Settings
  reference** section above in the same change.
- When you change hook scripts or policy files, update
  `.claude/hardening/README.md`.
- See [`CLAUDE.md`](CLAUDE.md) for the rules Claude Code itself should
  follow when modifying any of these files.
