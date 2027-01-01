# Stage 4a5-1h brief: row preview on every exception

Agreed by Caleb 2027-01-01 ("if there is an option to enter a value I need some sort of preview on the
row ... preview to defect description & comments should be enough context"). Stage page:
`projects/sara/stage-4a5-1h`. Base: branch `stage-4a5-1g-look-alikes` (tip 4bff1f5; not yet merged, it
merges first). Branch: `stage-4a5-1h-row-preview`. Boundaries: `.importlinter`.

## 1. Preview (returns)

1. Each exception dict from `api.review()` gains `"preview"`: a dict built from the exception's
   ReturnRow cells (as stored now, including 4a5-1e corrections) and, when matched, its asset:
   - `asset_ref`: the asset's ref if matched, else the row's asset ref cell, else "";
   - `site_ref`: the cell of the site asset ref column if present (e.g. RO123), else "";
   - `asset_class`: class cell or the matched asset's class name (bare name, no subsystem);
   - `location`: the level cells joined with " / " (the same join the review page uses), else the
     matched asset's location;
   - `result`, `defect_description`, `tech_notes`, `defect_severity`: the cells, trimmed.
   Built without a query per exception (load the rows and their assets once per page, as 4a5-1d did
   for counts). The 4a5-1d page bounds (under 5 s, query count not growing with exceptions) hold.
2. Exceptions panel: under the message, one muted line:
   `<asset_ref>[ (<site_ref>)] · <class> · <location> · <result>` (skip empty parts), then when set:
   `Defect: <description>` and `Comments: <tech notes>` and `Severity: <severity>`, each cut at 80
   characters with `...`, the full text in the element's `title` attribute. Rows with nothing to show
   show no preview line. Plain text, escaped.
3. The Sheet and Row columns stay.

## 2. Tests

1. `review()` preview fields for a matched row, an unmatched row (unknown asset), a corrected row
   (shows the corrected value) and a row with no cells.
2. Page: the preview line, the 80-char cut with the full text in `title`, HTML in a description is
   escaped; query count for a 2,000-exception return does not grow versus 200 exceptions by more than 5.
3. `make check` green, `lint-imports` green, `check_help` green (the guide's exceptions section
   mentions the preview line in one sentence).
