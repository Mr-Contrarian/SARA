# Stage 4a5-1g brief: "Also apply to N like this" groups per-row messages (bug fix)

Agreed by Caleb 2027-01-01 (real return: 77 "asset A00xxxx is not on this copy." exceptions each had to be
skipped by hand; no look-alikes because the message names the asset). Stage page:
`projects/sara/stage-4a5-1g`. Base: main (487014b plus this brief). Branch: `stage-4a5-1g-look-alikes`.
Boundaries: `.importlinter`.

## The bug

`returns/api.py` `_similar` / `similar_counts` group exceptions by kind plus the message after the row
prefix (`_bare`). Several messages embed a per-row value (asset ref, barcode, count, the new value),
so every exception is unique and the look-alike control never shows.

## 1. Fix (returns)

1. `evaluate.look_alike_key(kind: str, bare_message: str, column_key: str = "") -> str` (column_key is the
   exception's stored column key): the grouping key. Default: the bare
   message (today's behaviour). Per kind, the per-row part is dropped:
   - `unknown_asset` (`asset <ref> is not on this copy.`): key `is not on this copy`.
   - `duplicate_row` (`asset <ref> appears twice; ...`): key `appears twice`.
   - `duplicate_value` (`<label> <value> is also on row <n>.`): key `<column_key>|duplicate`.
   - `read_only_changed` (`<label> is read-only; the change to '<v>' will not be applied.`): key `<column_key>|read-only`.
   - `parent_unresolved` (`parent barcode <pb> is not a container on this site.`): key `parent unresolved`.
   - `container_has_children` (`<n> active assets are inside this container.`): key `container has children`.
   Implement by pattern per kind (regex on the bare message where needed, falling back to the bare message when it
   does not match). Kinds whose value IS the decision stay as today (class_changed from/to,
   bad_value, unknown_initials, unknown_manufacturer, new_location, missing_required, no_work_order).
2. `_similar`, `similar_counts` and apply-to-similar in `resolve` use `(kind, look_alike_key(...))`
   instead of `(kind, _bare(...))`. The section-1.3 no-access look-alike test of 4a5-1e is unchanged.
3. Apply to similar only applies an action the look-alike also allows (today's rule); nothing else
   changes (messages, actions, layout, performance bounds of 4a5-1d).

## 2. Tests

1. Unit tests of `look_alike_key` for each listed kind and the fallback.
2. A staged fictional return with 5 `unknown_asset` rows (different refs) and 2 `duplicate_value`
   rows on different labels: the page shows `Also apply to 4 like this` on the unknown ones; skip row
   with apply to similar skips all 5 in one POST; the two duplicate_value rows are not look-alikes of
   each other.
3. `make check` green, `lint-imports` green, `check_help` green.
