# Stage 4a5-1e brief: fix rows on the review page

Agreed by Caleb 2027-01-01 (real-data dry run: 14 defects with no labour, 12 of them "couldn't get
access"; fixing them by re-importing a corrected workbook defeats the purpose). Stage page:
`projects/sara/stage-4a5-1e`. Base: main 50babaf (4a5-1c and 4a5-1d merged). Branch:
`stage-4a5-1e-row-fix`. Boundaries: `.importlinter` and spec sections 10 and 13; where this brief
conflicts with them, stop and report.

Loop link: a coordinator reviewing a staged return (either source: SARA copy or completed workbook)
completes missing values, picks valid values and turns access failures into "Not tested - no access"
on the review page, then approves, without touching the workbook. Scenario step 14.

## 1. Row corrections (returns)

1. `api.correct_row(row_id: int, values: dict[str, str], user, apply_to_similar_of: int | None = None)
   -> int`: sets `ReturnRow.cells[key] = value` (trimmed; an empty value removes the key) for each
   given column key, then runs the checks once (`_refresh`) and returns the number of rows changed.
   Only while the return is staged (`_staged` refusal as today). Keys must be copy column keys
   (`rounds_api.column_keys()`); other keys refused with `<key> is not a column of this return.`
   A value the checks would refuse is NOT stored: validate the new cells of the row through the same
   code path the import uses (a value-list column takes only its list's values, a number column only
   numbers, a date column only dates); refusal text is the same message the import would raise,
   and nothing is saved.
2. `apply_to_similar_of=<exception id>`: the same values are written to the row of that exception and
   of every look-alike (`_similar`, same kind and bare message, unresolved, rows not skipped), in one
   pass, one `_refresh`.
3. `api.mark_no_access(row_id: int, user, apply_to_similar_of: int | None = None) -> int`: for a row
   whose result is `Fail - defect raised` (RoundResult.Result.FAIL), sets `result` to `Not tested - no access`, appends the defect
   description to `tech_notes` (`"; "` between when both are set) and removes `defect_description`,
   `defect_severity`, `defect_material`, `defect_labour`, `defect_plant` and `defect_needs_inspection` if
   present. Refused with `Only a failed row can be changed to no access.` for other rows. With
   `apply_to_similar_of`, every row of that exception and its look-alikes that is a Fail row; the
   look-alike test for this action is: same kind, and same `defect_description` text (case-blind,
   trimmed), so the 12 "Couldn't get access to the cell" rows go in one action.
4. Audit: each changed row gets one AuditEntry (action `update`, model ReturnRow, the acting user)
   whose before/after hold only the changed keys. The History panel lists them as
   `Row <n>: <column label> '<old>' -> '<new>'` (one line per changed key; `(blank)` for none).
   The cells as first staged stay recoverable from the audit trail.
5. Nothing can be corrected after approval or rejection.

## 2. Review page (returns)

1. An open exception of kind `missing_required` or `bad_value` whose `column_key` is a copy column
   gets an inline form (POST `returns:correct`, URL `<return_id>/row/<row_id>/correct/`):
   - a value-list column: a select of the list's current values;
   - Result column: a select of `result_values()`;
   - any other column: a text input;
   plus `Also apply to <n> like this` (checkbox) when the exception has look-alikes, and a
   `Save value` button. Success message `Saved: <n> row(s) changed.` and back to the return.
2. `missing_required` exceptions that name several columns (e.g. Labour required, or Needs
   inspection) show one input per named column; at least one must be given.
3. A row whose result is `Fail - defect raised` and that has an open exception gets a `Change to no access`
   button (POST `returns:no_access`, URL `<return_id>/row/<row_id>/no-access/`) with the same
   `Also apply to <n> like this` checkbox (n from the section 1.3 look-alike test). Success message
   `Changed to no access: <n> row(s).`
4. Refusals show as the page error, nothing saved. Permission: the return's change permission (same
   as resolve).
5. Performance: with the real-size case (900 rows, 1,700 exceptions) a correction with apply to
   similar over 60 rows and its re-check finish under 5 s; the page stays under 5 s.
6. Help: `docs/guide/return-review.md` gains `## Fix a row on the review page` (missing values,
   picking a valid value, change to no access, where the history shows). `check_help` passes.

## 3. Not in this stage

Editing any cell of any row; editing rows with no exception; changing register values (they stay
accept/reject on Changes); reclassifying exception kinds; billing changes.

## 4. Tests and scenario

1. Tests for every refusal text, the validation path (bad list value, non-number labour refused and
   not stored), apply to similar (only look-alikes, skipped rows untouched), mark_no_access moving the
   description into notes and clearing the defect columns, the audit entries and History lines, the
   staged-only guard, the two screens and their messages, and the performance bound on fictional
   data.
2. Scenario step 14 (`test_14_fix_rows_on_review` in `tests/e2e/test_round_trip.py`, after step 13):
   stage a completed fictional workbook with (a) a Fail row with no labour and description
   `No access to cell` (three such rows), (b) a Fail row with a real defect and no labour, (c) a row
   with a severity not on the contract's scale. Through the test client: change (a) to no access with
   apply to similar (3 rows), fill labour on (b), pick a valid severity on (c); the return then has
   none of those exceptions open; approve; the handover shows the three as `Not tested - no access`,
   the defect report holds (b) and (c) only.
3. `make check` green (`pytest -n auto`), coverage floors held, `lint-imports` green, `check_help`
   green.
