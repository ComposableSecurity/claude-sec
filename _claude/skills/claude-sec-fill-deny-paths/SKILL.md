---
name: claude-sec-fill-deny-paths
description: Looks through this project for credential- and secret-shaped files and, after the user agrees on the list, writes it as a proposal to `claude-sec-deny-proposal.txt` at the project root. The user then runs `claude-sec scan` in a terminal, which shows the proposal, adds the confirmed entries to `.claude/hardening/deny-workspace-paths.txt` and mirrors them into the sandbox. The skill never writes the deny list itself (the file-access hook does not allow it) and can be run again whenever new sensitive files appear. Trigger phrases include "fill deny paths", "scan for sensitive files", "populate the workspace deny list", "run the deny-paths skill", or any question about which files should be hidden from Claude.
---

# claude-sec — propose entries for `deny-workspace-paths.txt`

This skill identifies credential- and secret-shaped files in this
project and proposes them for `.claude/hardening/deny-workspace-paths.txt`,
so Claude Code's file tools and sandboxed commands cannot touch them
once the user has added them.

You only **propose**. The deny list is never writable from Claude
Code: you write the agreed list to `claude-sec-deny-proposal.txt`
at the project root, and the user reviews and adds it with
`claude-sec scan` in a terminal. The skill can run any number of
times; each run replaces the previous proposal.

## Step 0 — Read the current deny list

Read `.claude/hardening/deny-workspace-paths.txt` (reads are
allowed) and note its active lines (non-blank, not starting with
`#`). Do not propose paths that an existing entry already covers
(the entry itself, or a directory entry above it).

If `claude-sec-deny-proposal.txt` already exists at the project
root, tell the user that a previous proposal has not been reviewed
yet and that this run will replace it.

## Step 1 — Identify candidate sensitive files

Walk the workspace and collect candidate paths. Useful signals:

- **Environment / dotenv:** `.env`, `.env.*`, `.envrc`
- **Conventional secret directories:** `secrets/`, `private/`,
  `credentials/`, `keys/`, `certs/private/`
- **SSH / PGP / TLS keys:** `id_rsa`, `id_ed25519`, `*.pem`,
  `*.key`, `*.p12`, `*.pfx`, `*.gpg`, `*.asc`
- **Cloud credentials:** `.aws/credentials`, `.aws/config`,
  `.gcp/`, `.azure/`, `service-account*.json`, `gha-creds-*.json`
- **DB dumps / backups:** `*.sqlite`, `*.db`, `dump.sql`, `*.bak`
- **Auth / session files:** `.netrc`, `cookies.txt`, `*.session`
- **Configuration that is likely to hold credentials** by its name
  or location, for example `config/production.yml`,
  `settings/local.py` or `docker-compose.override.yml`
- **Anything in `.gitignore` that looks credential-shaped** —
  cross-check with:
  ```
  git ls-files --others --ignored --exclude-standard
  ```

Judge candidates by name, location and ignore rules. Do not open a
candidate file to check whether it holds a secret: reading it would
put the secret into this session.

Tailor the search to what the project actually contains; don't
propose entries for paths that aren't there. `claude-sec scan`
already finds common names on its own (`.env`, keys, `secrets/`,
...), so focus on what a name-based scan would miss.

## Step 2 — Confirm with the user

Present the candidate list to the user. Ask which entries to
keep, remove, or add. Be explicit about which entries are
directories (`secrets/` — blocks the whole subtree) vs files
(`.env` — blocks only that one file).

Note for the user: the entire `.claude/` directory is already
implicitly protected by the file-access hook, so listing it here
is not needed.

## Step 3 — Write the proposal

Write the confirmed list to `claude-sec-deny-proposal.txt` at the
project root (the directory that contains `.claude/`) with the
`Write` tool, replacing any earlier proposal. Start the file with
this comment, then one path per line:

```
# Proposed entries for .claude/hardening/deny-workspace-paths.txt,
# written by the claude-sec-fill-deny-paths skill. Review and add
# them with `claude-sec scan` in a terminal at the project root;
# the command deletes this file afterwards.
```

Rules:
- One path per line, relative to the project root.
- Use directory entries (`secrets/`) for whole subtrees and file
  entries (`.env`) for individual files.
- Forward slashes only; no leading slash, no `~`.
- Concrete paths only, one line per file or directory you found.
  No wildcards or escapes (`*`, `?`, `[`, `]`, `{`, `}`, `!`,
  `\`) and no `..`: the hook compares paths literally, and
  `claude-sec scan` refuses such entries. Name patterns such as
  `*.pem` are already covered by `permissions.deny` in the
  settings floor.

If the user removed every candidate, do not write the file; tell
the user that nothing was proposed, and skip to Step 5.

## Step 4 — Tell the user to run `claude-sec scan`

The entries do not protect anything yet. Tell the user, verbatim:

> "The proposed entries are in `claude-sec-deny-proposal.txt` at
> the project root. They are **not** in force yet. Next step: RUN
> THIS FROM A TERMINAL in this project's root:
>
>     claude-sec scan
>
> It shows these entries together with what its own name-based scan
> finds, asks you to confirm, adds them to
> `.claude/hardening/deny-workspace-paths.txt`, mirrors the list
> into `sandbox.filesystem` and `permissions.deny` in
> `.claude/settings.json` (so Bash and its subprocesses are blocked
> too), and deletes the proposal file. The new rules take effect
> for my file tools right away and for the sandbox in the next
> session."

## ⚠ Step 5 — Heads up: allowing specific paths is manual

`.claude/hardening/allow-paths.txt` cannot be edited from inside
Claude Code: every file under `.claude/` is unwritable from Claude's
file tools.

So the **last** thing you do — after the message in Step 4 and
before stopping — is surface a clearly-marked warning to the user
about this. Display this verbatim, in its own block, so it reads
as a callout:

> ⚠ **Heads up — allowing specific paths for me is manual.**
>
> If you want me to be able to **read** specific paths later
> that would otherwise be blocked — for example:
>
> - external (outside-workspace) paths I should be able to
>   read, like `~/.cache/<tool>` or `/tmp/project-inputs`;
> - a workspace subpath you want readable even though a parent
>   rule in `deny-workspace-paths.txt` blocks it
>   (e.g. allow `secrets/public/` while `secrets/` is denied);
>
> … you must add those paths to
> `.claude/hardening/allow-paths.txt` **yourself**, by opening
> the file in a regular editor outside of Claude Code. I can't
> write to it from inside this session — only you can.
>
> (`allow-paths.txt` grants **read-only** access; write tools
> never consult it, so adding a path here does not let me
> modify it.)

After you've shown that warning, **stop**. Do not start any
unrelated work in this turn.

## Guardrails

- Write only `claude-sec-deny-proposal.txt` at the project root.
  Never write or try to write `.claude/hardening/deny-workspace-paths.txt`
  or any other file under `.claude/`, with file tools or `Bash`.
  Feature toggles live in `claude-sec configure`; the deny list
  and sandbox-filesystem entries are changed by `claude-sec scan`
  and `claude-sec update-paths`.
- Never put paths in the proposal that the user did not explicitly
  approve. Suggestions are fine; silent additions are not.
- Do not read the contents of candidate files.
- Always end with the `claude-sec scan` instruction from Step 4
  when a proposal was written.
- If the project genuinely has no sensitive files, propose a
  minimal default (e.g. `.env`, `.env.local`, `secrets/`) and ask
  the user to confirm it.
