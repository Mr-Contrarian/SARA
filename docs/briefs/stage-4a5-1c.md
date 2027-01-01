# Stage 4a5-1c brief: sheet picker survives a bad heading row (bug fix)

Agreed by Caleb 2027-01-01 (bug found on his real-data dry run). Stage page: `projects/sara/stage-4a5-1c`.
Base: main 72ffc48 (4a5-1b merged). Branch: `stage-4a5-1c-sheet-fix`. Boundaries: `.importlinter`.

## The bug

`completed_import/views.py` `_read()` calls `reader.read()` for the chosen (or first) sheet and only
returns the sheet list when that read succeeds. When the first sheet fails at the given heading row
(e.g. `Heading <x> appears twice on row <n>.`), the ValidationError is raised before the list exists, so
the map step renders the Sheet select and the Site asset ref column select empty and the user cannot
pick another sheet. Reproduced with a workbook whose first tab is a totals sheet with a repeated
heading on row 16 and whose asset tab (third) is valid at row 16.

## 1. Fix (completed_import)

1. Both map steps (`import_completed` and `import_numbers`) get the sheet names first
   (`reader.sheet_names`) and keep them when the read fails: the Sheet select lists every sheet,
   with the posted/requested sheet selected (else the first), and the read error is shown as now.
2. When the read fails, the Heading row input keeps its value and the Site asset ref column select
   renders with only its blank option. Changing the sheet and/or heading row and submitting reads
   the new sheet (the existing reload control; if the map form has no reload button for the sheet,
   add `<button type="submit" name="action" value="reload" class="btn">Read sheet</button>` beside the
   heading row input, which re-reads without preview, stage or save).
3. No other behaviour changes. Register import already lists sheets before reading: add a test that
   proves it keeps the list on a bad heading row too, and fix it the same way only if the test fails.

## 2. Tests

1. A fictional workbook: sheet `Totals` with a repeated heading on row 3, sheet `Site` valid on row 3.
   For the completed import map step and the numbers import map step: GET with heading_row 3 shows
   the error, both `<option>`s for the sheets, and no site ref headings; choosing `Site` (GET and
   POST reload) shows the Site headings in the Site asset ref select.
2. The register import equivalent (section 1.3).
3. `make check` green, `lint-imports` green, `check_help` green. No scenario step needed.
