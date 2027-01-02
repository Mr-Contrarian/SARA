# Stage 4a9 brief: capture next visit, defect lifecycle, lookup fixes (one run)

Agreed by Caleb 2027-01-02 (plan for the contractor-for-FM workflow: register -> round workbook ->
returns -> review -> customer reports -> quotes). Missing asset details are "skipped for now and
grabbed next maintenance"; defects move open -> quoted -> approved -> rectified -> closed, and a
rectified defect is closed by a pass on the next round. Rule only: no manual stop gaps, nothing a
coordinator must remember. Base: main (7f13058). Branch: `stage-4a9-capture-defects`. Spec: 5a,
7, 8, 8c, 10, 11a. Fictional data only in tests and golden files. Scenario steps 28 and 29.

## Part A. Capture next visit

1. What needs capturing is worked out, not stored: an asset needs capture when (a) a detail its
   class code row requires is blank (the existing `missing_details`, customer_reports rows.py: move
   the rule to one place both modules use through an api, no contract loosened), or (b) a field
   marked `Capture on site when blank` (new flag on Field, Setup > Fields, default off) is blank
   for an asset whose class the field applies to, or (c) its location has a blank level where the
   site uses that level. Text per asset: the labels of what is missing, e.g. `Serial, Barcode`.
2. Round workbook: a new optional column `To capture` (in the column catalogue, default on for new
   sheet layouts and added to existing layouts once by migration, at the end) shows that text; the
   cells of the missing fields on that row get a light fill (same style on every sheet; no
   macros) and the Instructions sheet explains it. The column is read-only: returns ignore it.
3. When the return brings the values in, the asset no longer needs capture (nothing to clear,
   because it is worked out). The review screen shows a count `captured this round` (assets that
   needed capture before and do not after) and lists the ones still missing.
4. Screen Capture next visit (menu under Assets): per site, filters class group, class, location
   levels, what is missing; columns location, class, description, barcode, what is missing;
   counts per missing detail; Excel export. Home shows a tile with the count for the user's sites.
5. Source `to_capture` (list of labels) for layouts and customer templates (4a7 join rules apply).

## Part B. Defect lifecycle

1. Transitions (core owns the rules, one function each, audited with who and when):
   open -> quoted (when a quote with the defect is issued; exists) -> approved (quote approved;
   check it exists) -> rectified -> closed. Also open or approved -> rectified directly (work done
   without a quote), rectified -> open (reopen, reason required), any -> closed by a coordinator
   with a reason (`Closed without rectification`, e.g. duplicate or asset removed).
2. Mark rectified: from the defect record, from the Defect Report (tick several), and from a quote
   (`Mark this quote's defects rectified`). Records rectified on (date, default today), by
   (user), note. A rectified defect keeps its quote link.
3. Close by the next round, rule only: when a return is approved, every rectified defect on an
   asset that has a Pass in that return is closed (closed on = the date serviced, closed by round
   = the round, reason `Passed on round <period>`). A Fail with a new defect on that asset leaves
   the rectified defect rectified and the review lists it under `Rectified defect failed again`
   with Close and Reopen buttons. Open and approved defects are never closed by a pass; the review
   lists them under `Passed with open defects` (information only).
4. Round workbook: optional column `Open defects` (catalogue, default on for new layouts, added to
   existing layouts once at the end) shows the asset's open, quoted, approved and rectified
   defects as `D<id> <status>: <description>` (a list source; join rules from the layout), so the
   technician knows what to check. Read-only for returns.
5. Defect Report and record: show rectified on/by/note, closed on/by/reason. Sources for layouts
   and customer templates: `defect_status`, `rectified_on`, `rectified_note`, `closed_on`,
   `closed_reason`. The default Defect Report filter stays open, quoted and approved; rectified
   and closed by filter.
6. Defect numbers shown to users are `D<id>` everywhere they appear (report, record, workbook).

## Part C. Fixes from the 4a8 grade

1. Asset lookup list: page past 50 results (50 a page, next/previous) rather than stopping.
2. Lookup card and register show the status label (`Active`), not the stored value (`active`);
   check every screen and source that shows asset or defect status for the same slip.

## Tests and finish

1. A: each rule (a)-(c), the flag, workbook column and fills (golden files change for the new
   columns only, each diff explained in the commit), the value arriving by return removes the
   asset from the list, review counts, screen filters and export, the source.
2. B: every transition and its audit, the three Mark rectified routes, close by pass on approval,
   fail again, passed with open defects, reopen, close with reason, the workbook column, sources.
3. C: paging, status labels.
4. Scenario step 28 (`test_28_capture_next_visit`): a scenario asset missing its serial is listed,
   the round workbook marks it, the return fills it, the list drops it. Step 29
   (`test_29_defect_lifecycle`): defect raised -> quoted -> approved -> rectified -> closed by the
   next round's Pass.
5. Commits: A, B1-B3, B4-B6, C, tests and guide; one commit each with its tests.
6. `make check` green (`-n auto`), coverage floors held, `lint-imports` (no contract loosened),
   `check_help` (guide: capture next visit, defect lifecycle), `makemigrations --check` clean.
   Rounds and returns must not import quotes or reports (existing contracts): reach defects
   through core.
