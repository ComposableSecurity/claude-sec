#!/usr/bin/env bash
# Thin wrapper around check-file-access.py for macOS / Linux.
#
# Locates a Python interpreter on PATH (python3, then python) and execs
# the policy script with stdin/stdout forwarded.
#
# Interpreter lookup only trusts absolute PATH entries outside the
# project, so a python3 planted in the repository (or reached through
# a relative PATH entry such as ".") is never executed. There is no
# environment override for the interpreter. Python runs in isolated
# mode (-I): PYTHON* environment variables, the user site directory
# and the script's own directory are ignored on import.
#
# Fail-closed behavior: if no Python is found, emit a PreToolUse deny
# JSON object and exit 0. Returning a deny here is intentional — a
# missing interpreter on a host that wired up this hook means the
# policy cannot be evaluated, so we must not silently allow the call.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
PROJECT_ROOT="$(cd "$DIR/../.." && pwd)"

IFS=: read -r -a PATH_DIRS <<< "${PATH:-}"
for PY in python3 python; do
  for D in "${PATH_DIRS[@]}"; do
    case "$D" in
      /*) ;;                                  # absolute entries only
      *) continue ;;
    esac
    case "$D/" in
      "$PROJECT_ROOT"/*) continue ;;          # nothing from the project
    esac
    if [ -f "$D/$PY" ] && [ -x "$D/$PY" ]; then
      exec "$D/$PY" -I "$DIR/check-file-access.py" "$@"
    fi
  done
done

# No interpreter available — fail closed.
printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"hardening hook denied: no Python interpreter found in an absolute PATH entry outside the project (tried python3, python). Install Python 3.9+ or remove the hook from .claude/settings.json."}}'
exit 0
