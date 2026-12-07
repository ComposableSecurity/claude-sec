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
  are merged **per hook**, not per `matcher`. Every hook in a
  snippet carries a `statusMessage` starting with `claude-sec:`.
  Before the snippet's group is added, the snippet's own earlier
  hooks are taken out of groups with the same `matcher`: hooks with
  the same `statusMessage`, and the snippet's hook without it
  (installed before the marker existed). The snippet's group takes
  the place of the first group emptied that way, or is appended.
  Other groups and hooks, including the user's own hooks with the
  same `matcher`, are kept.
- **Other arrays** are appended only if the new element is not
  already present (set-style merge).
- **Scalars** are replaced.

This makes `claude-sec configure` idempotent: running it again with
the same answers leaves `.claude/settings.json` unchanged.

## Feature state and disabling

`claude-sec configure status` compares each `patch` with the
settings: `on` when every value, list item and hook of the patch is
present, `off` when none is, and `partial` otherwise (also when one
of the snippet's own hooks, found by its `statusMessage`, exists
with other content). Hooks of anyone else are ignored. The feature
name is the file name without the `NN-` prefix and `.json`.

`claude-sec configure disable <feature>` (or answering "no" to
keeping a feature) reverses the patch:

- **Scalars** are removed only if they still have the patch value
  and the floor does not define them.
- **List items** of the patch are removed, except items the floor
  list also has.
- **Hooks** are removed only if they are identical to the patch
  hook (with or without the `statusMessage` marker); an own hook
  changed by hand is kept and reported. Groups left without hooks
  are removed. Other hooks are not touched.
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
  entry (for example the file-access hook).

Keys the floor does not define, new list items and hook entries
with new matchers are allowed.

## Adding a feature

1. Pick a leading number (`10`, `20`, `30`, …) for display order.
2. Drop a new `<NN>-<slug>.json` file in this directory.
3. Update the **Settings reference** section of root `README.md`
   to document what the feature adds.
