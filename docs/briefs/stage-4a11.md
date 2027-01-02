# Stage 4a11 brief: import held rows, subsystem-then-class answers, manufacturer aliases (one run)

Agreed by Caleb 2027-01-02 while importing a second site's register: "Decide later" blocks the
whole import; unknown classes can only be mapped to classes of the row's own subsystem; one long
class list; a misspelt manufacturer cannot be pointed at a correct spelling that is also new in the
same file. Agreed design: rows with an open answer are held back, the rest import, held rows are
assigned later and only then enter the register ("hold back the asset rows until assignment is
finished"). Base: main (7635515). Branch: `stage-4a11-import-held-rows`. Spec: 9 (register import),
11a. Fictional data only in tests and golden files. Scenario step 30.

## Part A. Held rows

1. On the preview, open answers (pending subsystems, classes, list values) no longer block the
   import. The preview says how many rows will be held and why (per open answer), next to the
   existing row-error count. Row errors keep today's rule (fix or "Skip rows with errors").
2. Importing writes every other row as today and stores each held row on the run: the file row
   number, the row's cells as read (values only), the resolved parts it already has (location
   path, subsystem, make, field values that resolved) and what is open. Held rows are not assets:
   they appear in no register, report, round, billing, capture list or count. The result page
   shows `Held for assignment: N` with a link.
3. Screen Assets > Outstanding from import (menu entry; Admin and Coordinator): per site, one list
   of all held rows from all runs, filters run, what is open, subsystem as typed, class as typed,
   text search; columns row, location, subsystem and class as typed, description, make, model,
   barcode, serial, what is open. Tick rows (and "tick all shown"), then assign: subsystem then
   class (Part B picker), or create a class under the chosen subsystem; list values the same way.
   Assign imports the ticked rows as assets through the same code path as the import (ref numbers,
   locations, codes, audit, one transaction), and they leave the list. Rows still open for another
   reason stay. "Remember this answer" (default off here, since rows with the same text may differ)
   saves the alias of Part B 2. Discard (with a reason) removes held rows without importing.
   Home shows a tile with the count.
4. Undo of a run also removes its held rows; undo stays refused once any held row of that run has
   been assigned (say why). Stale-run and re-upload rules stay as they are; a re-upload of the
   same file does not duplicate rows held by an earlier run (match on site asset ref or barcode
   when present, otherwise say the earlier run still holds rows from this file).

## Part B. Subsystem then class

1. Every "use existing class" answer (import resolve screen and Outstanding from import) is two
   linked dropdowns: subsystem (top-level class group), then the classes under it (with their
   group path where the subsystem has subgroups). Any subsystem may be chosen. Works without
   JavaScript (the second list fills after choosing the subsystem and pressing a button) and with
   it (fills at once). No inline styles (existing test).
2. A class answer saved as an alias is keyed on the pair (subsystem as typed, class as typed), so
   "Other" under one subsystem never remaps "Other" elsewhere. Existing global class aliases keep
   working; a pair alias wins over a global one. Choosing a class under another subsystem moves
   the row to that subsystem (its work order rules follow). Aliases are listed and removable on
   the class's Setup page.
3. Rows whose subsystem is blank can be answered the same way.

## Part C. Manufacturer aliases

1. In the import's manufacturer table the answer reads "Is alias of": existing makes plus the other
   new names found in the same file (e.g. `Senstrar` -> `Senstar` when both are new). The chosen
   name is created once; the misspelling becomes its alias; chains are refused (an alias of a
   name that is itself made an alias).
2. Setup > Manufacturers: "Add alias" on a make (validated: not another make's name or alias).
   Merge stays as it is.
3. Trailing and repeated spaces are trimmed before matching makes and classes (`Ethernet Directr `).

## Part D. Leftovers

1. Wall-clock limits in tests fail on slow shared CI runners (GitHub: 5.1 s and 5.5 s against 5 s in
   `returns/tests/test_row_preview.py:103` and `test_row_fix_screens.py:104`; query counts were
   flat). Keep every query-count assertion strict; scale time limits by a factor from the
   environment (`SARA_TEST_TIME_FACTOR`, default 1, set to 3 in the CI workflow), in one helper.
2. Tighten `tests/test_report_pages_4a8.py` register budget (120) to the measured count plus a
   small margin, and add the same kind of budget for Capture next visit (4a10 item 4).

## Tests and finish

1. A: preview counts, held rows stored and absent from every report and count, assign (class,
   created class, list value, several at once, remember on/off), discard, undo rules, re-upload,
   Home tile, query-flat guard (4a10 helper) on the Outstanding screen.
2. B: linked picker with and without JavaScript, cross-subsystem mapping moves the row, pair alias
   versus global alias, blank subsystem.
3. C: alias of a same-file new name, chain refused, Add alias validation, trimming.
4. D: the helper and its use; budgets.
5. Scenario step 30 (`test_30_held_rows`): a second site's register with a class "Other" under two
   subsystems and a misspelt make; import holds the "Other" rows; assign half to one class and
   half to another from Outstanding; the misspelt make lands on the correct one.
6. Commits: A1-A2, A3-A4, B, C, D, tests and guide; one commit each with its tests.
7. `make check` green (`-n auto`), coverage floors held, `lint-imports` (no contract loosened),
   `check_help` (guide: outstanding from import, manufacturer aliases), `makemigrations --check`.
