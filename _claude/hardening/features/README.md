# Optional feature snippets

This directory ships with the hardening template and ends up at
`.claude/hardening/features/` in every consumer project. Each
`*.json` file describes one optional security layer that
`claude-sec configure` can merge into the project's
`.claude/settings.json`. Files are processed in alphabetical order
(the leading `NN-` prefix controls the order they're presented to
the user).

`claude-sec configure` reads the snippets from its own checkout
(`_claude/hardening/features/` next to the `claude-sec` script),
not from the project. The copy in the project is for reference
only, so a repository cannot ship its own snippets that rewrite the
settings when someone runs `configure` in it.

## File format

```json
{
  "title": "Short feature name shown in the prompt",
  "description": "One- or two-sentence explanation of what enabling adds.",
  "minClaudeVersion": "Optional. Oldest Claude Code version the patch needs, e.g. 2.1.314",
  "recommended": true,
  "patch": { /* JSON fragment to merge into .claude/settings.json */ }
}
```

`recommended` is optional. When it is `true`, the prompt defaults to
yes (`[Y/n]`), so pressing Enter enables the feature; otherwise it
defaults to no (`[y/N]`).

`minClaudeVersion` is optional. When it is set, `claude-sec
configure` compares it with the version reported by `claude
--version`: if the installed Claude Code is older, the feature is
skipped without a prompt; if the version cannot be detected, a
warning is printed and the user is still asked. Only `patch` is
merged into the settings; `title`, `description`,
`minClaudeVersion` and `recommended` are metadata.

## Merge semantics

`claude-sec configure` recursively merges `patch` into the live
settings:

- **Objects** are deep-merged (keys in `patch` are added to the
  target; nested objects recurse).
- **Hook arrays** (`hooks.SessionStart`, `hooks.PreToolUse`, etc.)
  are **upserted by `matcher`** — if the target already has an
  entry with the same `matcher`, it is replaced; otherwise the new
  entry is appended.
- **Other arrays** are appended only if the new element is not
  already present (set-style merge).
- **Scalars** are replaced.

This makes `claude-sec configure` idempotent: running it again with
the same answers leaves `.claude/settings.json` unchanged.

## Feature state and disabling

`claude-sec configure status` compares each `patch` with the
settings: `on` when every value, list item and hook entry of the
patch is present, `off` when none is, and `partial` otherwise (also
when a hook entry with the patch's `matcher` exists with other
content). The feature name is the file name without the `NN-`
prefix and `.json`.

`claude-sec configure disable <feature>` (or answering "no" to
keeping a feature) reverses the patch:

- **Scalars** are removed only if they still have the patch value
  and the floor does not define them.
- **List items** of the patch are removed, except items the floor
  list also has.
- **Hook entries** are removed only if they are identical to the
  patch entry; a changed entry with the same `matcher` is kept and
  reported.
- **Objects and lists** left empty are removed unless the floor
  defines them.

Afterwards the deny list is mirrored again, the same way as
`claude-sec update-paths`, so a path that both the patch and
`deny-workspace-paths.txt` add stays in `sandbox.filesystem`. On
any error the previous settings are restored.

## Floor check

A patch may only add to the security floor (`_claude/settings.json`
in the same checkout). `claude-sec configure` refuses a snippet, and
restores the previous settings, when its patch:

- sets a key that the floor defines to a different value (for
  example `sandbox.enabled: false`), or changes its type;
- contains a hook entry with the same `matcher` as a floor hook
  entry, which the upsert would otherwise replace (for example the
  file-access hook).

Keys the floor does not define, new list items and hook entries
with new matchers are allowed.

## Adding a feature

1. Pick a leading number (`10`, `20`, `30`, …) for display order.
2. Drop a new `<NN>-<slug>.json` file in this directory.
3. Update the **Settings reference** section of root `README.md`
   to document what the feature adds.
