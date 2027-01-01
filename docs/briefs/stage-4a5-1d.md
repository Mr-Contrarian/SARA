# Stage 4a5-1d brief: return review page fast with thousands of exceptions (bug fix)

Agreed by Caleb 2027-01-01 (he asked to land on the review page after staging; on his real return of
847 rows and 1,696 exceptions the page takes 40-80 s, so he is left on the import page). Stage page:
`projects/sara/stage-4a5-1d`. Base: branch `stage-4a5-1c-sheet-fix` tip 21579b1 (not yet merged; it will
be merged before this). Branch: `stage-4a5-1d-review-speed`. Boundaries: `.importlinter`.

## The bug

`returns/views.py` `return_detail` calls `api.similar_count(e["id"])` once per unresolved exception;
each call runs `_similar()`, which loads every exception of the same return and kind (O(n^2), one query
per exception). Profile on the real return: 3,606 queries, 78 s of 80 s inside `similar_count`.

## 1. Fix (returns)

1. New `api.similar_counts(return_id) -> dict[int, int]`: {exception id: how many OTHER unresolved
   exceptions (rows not skipped) share its kind and bare message}, computed in one query plus an
   in-memory group by (kind, `_bare(message)`). Same numbers as `similar_count` for every exception
   (resolved or skipped-row exceptions get 0).
2. `return_detail` uses it (one call per page). `similar_count` stays for other callers.
3. `resolve(..., apply_to_similar=True)`: load the look-alikes once (as now) and write them with one
   `bulk_update` (resolution, picked_id, resolved_by, resolved_at) instead of one save each; the audit
   trail must still get one entry per resolved exception exactly as today (if audit entries are written
   by `save()` signals, write the same entries explicitly with `bulk_create`). `_refresh(ret)` once.
4. No change to messages, actions, counts or the page layout.

## 2. Tests

1. `similar_counts` equals `similar_count` for every exception on a fictional return with mixed kinds,
   prefixes, resolved and skipped rows.
2. Performance (view level, test client, fictional data): a staged return with 2,000 exceptions (10
   kinds/messages) renders `returns:return_detail` in under 5 s and under 60 queries; resolving one with
   apply_to_similar that covers 1,000 look-alikes finishes in under 5 s and leaves 1,000 audit entries
   as before.
3. `make check` green, `lint-imports` green, `check_help` green.
