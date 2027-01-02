# Stage 4a7 brief: combined columns, list formatting out of code, 4a6 follow-ups

Agreed by Caleb 2027-01-02: "for the work orders stick to numbers only joined, also why are the
frequency labels built into the code? If i wanted that then i would create a custom field function
which can join fields together and present them as a singular field. location description as an
example would be another prime candidate, that way we can remove as much [customer] specific logic
out of the code as possible into functional abstractions". Stage page: `projects/sara/stage-4a7`.
Base: main (04a04ce). Branch: `stage-4a7-combined-columns`. Spec: 10 (report data sources), 11a
rules 5 and 7, 13 stages 4a3, 4a5-1. Fictional data only in tests and golden files.

Loop link: a customer template column that needs several values in one cell (work order numbers,
a location description, "class - description", labelled work orders if a customer wants them) is
set up on the template screen, not coded; the code only supplies plain values. Scenario step: 25.

## 1. Plain values from code

1. Every multi-valued source hands the filler a list of plain values, never pre-joined text with
   labels: `work_orders` is the client WO numbers only (no frequency codes); `technician_names`,
   `frequencies`, `round_work_orders` and any other joined source likewise. Header cells too (the
   defects header `work_orders`).
2. Search `customer_reports` (rows, sources, filler) and `reports` for every place the code joins or
   labels values (`"; ".join`, `" / ".join`, `", ".join`, f-strings like `"{code}: {wo}"`,
   `_one_or_various`). Each either becomes a plain value or list, or stays with a one-line reason
   (e.g. an internal key); list them all in the report.
3. A list-valued source in a column or header cell gets the column's `Join with` text (default
   `; `) and `Skip blanks` (default on) and `Remove repeats` (default on). Existing columns keep
   working with those defaults, so `work_orders` now fills `WA14428316; WA14428296` (Caleb's
   decision: golden files change for this; explain each golden diff in the commit).

## 2. Combined columns (customer_reports)

1. A template column or header cell can be `Combined`: an ordered list of parts, each a source
   (any source the template kind offers, list-valued ones included with their own join) or fixed
   text, with optional text before and after each part; a `Join with` between parts; `Skip blanks`
   (default on: a blank part and its before/after text are left out, and no doubled separators).
   Example set-ups the guide shows: location description = site / level 1 / level 2 / level 3 /
   level 4 joined with ` / `; labelled work orders = `work_order:3M` with text before `3M: ` plus
   `work_order:6M` with `6M: `, joined with `; `; `class - description`.
2. Output type applies to the combined text (text only; a combined column cannot be number or
   date, refused with a message).
3. Screen: on the template's column editor, `Combine...` opens a part list (add, remove, move
   up/down, source picker grouped as today, fixed text, before/after, join, skip blanks) with a live
   preview of the first three rows of the chosen scope. Saving validates every source against the
   template kind.
4. Stored as data on the column (JSON parts list validated on save); exported and imported by the
   4d `customer_templates` package section (round trip test).
5. `location_path` stays as a convenience source but its separator is the column's `Join with`
   (default ` / `), so no separator is fixed in code.

## 3. Follow-ups from the 4a6 grade

1. Backup files are written readable by the owner only (0600 on POSIX; on Windows inherit the
   install folder's user-only ACL, which install.ps1 sets); test on POSIX.
2. Tests that need `pg_dump`/`pg_restore` find them the way the product does (`find_tool`, honouring
   `SARA_PG_BIN`), not `shutil.which` only.
3. `scripts/build_wheels.py` misses packages required only on Windows by environment markers
   (Django's `tzdata; sys_platform == "win32"`): add them explicitly and test the build's download
   list includes `tzdata`.

## 4. Tests and scenario

1. Each list-valued source fills as a list with the column's join, skip blanks and repeats rules.
2. Combined: parts in order, before/after text, blanks skipped without doubled separators, fixed
   text, list-valued parts, header cells, invalid source refused, number/date output refused,
   preview rows, package round trip.
3. Scenario step 25 (`test_25_combined_columns`): a fictional customer template with a location
   description combined column and a labelled work orders combined column fills the expected text.
4. `make check` green (`-n auto`), coverage floors held, `lint-imports` (no contract loosened),
   `check_help` (guide: combined columns), `makemigrations --check` clean.
