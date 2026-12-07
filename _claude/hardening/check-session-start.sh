#!/usr/bin/env bash
# SessionStart hook: nudge the user when first-time setup is
# incomplete. Runs these checks:
#
#   1. Has the workspace deny list been populated?
#      (deny-workspace-paths.txt must have at least one active rule)
#      And is a claude-sec-deny-proposal.txt from the deny-paths skill
#      waiting at the project root to be added with `claude-sec scan`?
#
#   2. Is the security-guidance plugin enabled, and
#      a) is a claude-security-guidance.md draft waiting at the
#         project root to be reviewed and installed with
#         `claude-sec guidance`? or
#      b) is no guidance installed (.claude/claude-security-guidance.md
#         missing or empty) and has the user not declined it?
#
# Each failed check contributes a banner block. The blocks are
# concatenated into a single hookSpecificOutput.additionalContext
# payload telling Claude to greet the user with the banner(s) on
# its first turn. Silent (exit 0, no output) when all checks pass.
#
# SessionStart-hook stdout is consumed by Claude Code as additional
# context for the model rather than printed straight to the user's
# console, so we emit structured JSON instead of plain echo.
set -u

DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
DENY_PATHS_FILE="$DIR/deny-workspace-paths.txt"
SETTINGS_FILE="$DIR/../settings.json"
SKILL_FILL_DENY="$DIR/../skills/claude-sec-fill-deny-paths/SKILL.md"
SKILL_GEN_GUIDANCE="$DIR/../skills/claude-sec-generate-security-guidance/SKILL.md"

# The plugin loads .claude/claude-security-guidance.md. The skill
# writes a draft at the project root (parent of .claude/), and
# `claude-sec guidance` installs it after the user confirms it.
PROJECT_ROOT="$(cd "$DIR/../.." 2>/dev/null && pwd || true)"
GUIDANCE_FILE="$DIR/../claude-security-guidance.md"
GUIDANCE_DRAFT="${PROJECT_ROOT:-..}/claude-security-guidance.md"
GUIDANCE_DECLINED="$DIR/guidance-declined"
DENY_PROPOSAL="${PROJECT_ROOT:-..}/claude-sec-deny-proposal.txt"

# ---------- check 1: deny list ----------
# True if deny-workspace-paths.txt has no active (non-blank,
# non-comment) rules — i.e. the workspace setup hasn't been done.
deny_paths_empty=true
if [ -f "$DENY_PATHS_FILE" ] \
   && grep -qE '^[^[:space:]#]' "$DENY_PATHS_FILE" 2>/dev/null; then
    deny_paths_empty=false
fi
# 1b: a proposal from the deny-paths skill waits for `claude-sec scan`.
deny_proposal_pending=false
if [ -f "$DENY_PROPOSAL" ]; then
    deny_proposal_pending=true
fi

# ---------- check 2: security-guidance plugin / guidance file ----------
plugin_enabled=false
if [ -f "$SETTINGS_FILE" ] \
   && grep -qE '"security-guidance@claude-plugins-official"[[:space:]]*:[[:space:]]*true' \
              "$SETTINGS_FILE" 2>/dev/null; then
    plugin_enabled=true
fi
# 2a: a draft at the project root waits for `claude-sec guidance`.
guidance_pending=false
# 2b: nothing installed yet (missing or empty file), no draft, and
#     the user has not declined the guidance.
guidance_missing=false
if [ "$plugin_enabled" = true ]; then
    if [ -f "$GUIDANCE_DRAFT" ]; then
        guidance_pending=true
    elif [ ! -s "$GUIDANCE_FILE" ] && [ ! -e "$GUIDANCE_DECLINED" ]; then
        guidance_missing=true
    fi
fi

# If no check fires, stay silent.
if [ "$deny_paths_empty" = false ] && [ "$guidance_missing" = false ] \
   && [ "$guidance_pending" = false ] && [ "$deny_proposal_pending" = false ]; then
    exit 0
fi

# ---------- JSON encoder ----------
json_escape() {
    local s="$1"
    s="${s//\\/\\\\}"
    s="${s//\"/\\\"}"
    s="${s//$'\n'/\\n}"
    s="${s//$'\r'/\\r}"
    s="${s//$'\t'/\\t}"
    printf '%s' "$s"
}

emit_context() {
    local escaped
    escaped="$(json_escape "$1")"
    printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "$escaped"
}

# ---------- banner blocks ----------

DENY_BANNER='================================================================
  claude-sec — first-time setup: deny paths
================================================================
This project ships the claude-sec hardening template but the
workspace deny list has not been populated yet
(.claude/hardening/deny-workspace-paths.txt has no active rules).
The default policy is in force, but no project-specific deny
rules have been written.

To populate the deny list, run this in a terminal at the
project root (deterministic scan, you confirm the list, and it
mirrors the result into the sandbox):

    claude-sec scan

The agent can also look for sensitive files that a name-based
scan misses, with the skill:

    /claude-sec-fill-deny-paths

The skill only proposes entries (in claude-sec-deny-proposal.txt
at the project root); claude-sec scan shows them and adds the
ones you confirm.

Optional layers (native workspace boundary, security-guidance
plugin, Bash review prompt, MCP audit prompt, home credential
stores, credential environment variables) are enabled with
claude-sec configure.

If you enable the security-guidance plugin, also run the
/claude-sec-generate-security-guidance skill afterwards — it
writes a project-tailored claude-security-guidance.md that the
plugin loads as additional context.
================================================================'

GUIDANCE_BANNER='================================================================
  claude-sec — security guidance not installed
================================================================
The security-guidance plugin is enabled in .claude/settings.json
but .claude/claude-security-guidance.md is missing or empty.
Without it, the plugin'"'"'s reviews use only its built-in
checklist and have no project-specific context (threat model,
adversaries, sensitive assets, trust boundaries).

To draft a tailored file, run the skill:

    /claude-sec-generate-security-guidance

The skill reads this project'"'"'s own docs (README, SECURITY.md,
architecture/, dependency manifests) and, when context is thin,
asks you about the industry and stack to produce a focused
threat model and review checklist. It saves a draft at the
project root; you then review and install it from a terminal:

    claude-sec guidance

To keep the guidance empty and stop this reminder, run
claude-sec guidance and answer the prompt.
================================================================'

DRAFT_BANNER='================================================================
  claude-sec — security guidance draft waiting for review
================================================================
A claude-security-guidance.md draft is at the project root. The
security-guidance plugin does not load it from there. Review it
and install it into .claude/ from a terminal at the project root:

    claude-sec guidance

The command shows the draft, asks for confirmation and installs
it. If you do not confirm, the installed guidance stays as it is.
================================================================'

DENY_PROPOSAL_BANNER='================================================================
  claude-sec: deny list proposal waiting for review
================================================================
claude-sec-deny-proposal.txt at the project root lists paths the
deny-paths skill proposed for the workspace deny list. They are
not in force yet. Review and add them from a terminal at the
project root:

    claude-sec scan

The command shows the entries, asks for confirmation, adds them
to .claude/hardening/deny-workspace-paths.txt, mirrors them into
the sandbox and deletes the proposal file.
================================================================'

# ---------- handle missing skill files (diagnostic fallback) ----------
# If a skill is missing the message switches to a different
# diagnostic instead of recommending a skill the user does not have.

deny_missing_skill=false
guidance_missing_skill=false
if [ "$deny_paths_empty" = true ] && [ ! -f "$SKILL_FILL_DENY" ]; then
    deny_missing_skill=true
fi
if [ "$guidance_missing" = true ] && [ ! -f "$SKILL_GEN_GUIDANCE" ]; then
    guidance_missing_skill=true
fi

if [ "$deny_missing_skill" = true ] || [ "$guidance_missing_skill" = true ]; then
    msg="claude-sec status: hardening template appears incomplete."
    if [ "$deny_missing_skill" = true ]; then
        msg="$msg The claude-sec-fill-deny-paths skill is missing from .claude/skills/claude-sec-fill-deny-paths/SKILL.md."
    fi
    if [ "$guidance_missing_skill" = true ]; then
        msg="$msg The claude-sec-generate-security-guidance skill is missing from .claude/skills/claude-sec-generate-security-guidance/SKILL.md."
    fi
    msg="$msg As your very first response in this session, tell the user the template is incomplete and recommend they run \`./claude-sec .\` from their local claude-sec checkout to reinstall it, then restart the session."
    emit_context "$msg"
    exit 0
fi

# ---------- assemble the combined banner ----------

banners=""
if [ "$deny_paths_empty" = true ]; then
    banners="$DENY_BANNER"
fi
for extra in deny_proposal_pending:DENY_PROPOSAL_BANNER guidance_missing:GUIDANCE_BANNER guidance_pending:DRAFT_BANNER; do
    flag="${extra%%:*}"
    text_var="${extra#*:}"
    [ "${!flag}" = true ] || continue
    if [ -n "$banners" ]; then
        banners="$banners

${!text_var}"
    else
        banners="${!text_var}"
    fi
done

# ---------- assemble the instruction wrapper ----------

# Build a short list of which skills the user should be asked about
# (one or both, depending on which checks fired).
if [ "$deny_paths_empty" = true ] && [ "$guidance_missing" = true ]; then
    asks="recommend running claude-sec scan in a terminal, or ask whether they want to run /claude-sec-fill-deny-paths instead, and remind them that /claude-sec-generate-security-guidance is available afterwards"
elif [ "$deny_paths_empty" = true ]; then
    asks="recommend running claude-sec scan in a terminal, or ask whether they want to run /claude-sec-fill-deny-paths instead"
elif [ "$guidance_missing" = true ]; then
    asks="ask the user whether they want to run /claude-sec-generate-security-guidance now"
else
    asks="do not offer a skill"
fi
if [ "$deny_proposal_pending" = true ]; then
    asks="$asks; also tell the user that the proposed deny list entries are not in force until they run claude-sec scan in a terminal at the project root (you cannot add them yourself)"
fi
if [ "$guidance_pending" = true ]; then
    asks="$asks; also tell the user that the guidance draft must be reviewed and installed by running claude-sec guidance in a terminal at the project root (you cannot install it yourself)"
fi

emit_context "claude-sec status: this project's first-time setup is incomplete. As your very first response in this session, before doing anything else, display the following welcome banner(s) to the user VERBATIM, each inside its own fenced code block, exactly as written; do not paraphrase or summarize. After the banner(s), $asks.

$banners"
