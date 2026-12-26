# Stage 3b-3 brief: field realities (after Caleb's first round trip)

Read first, in full: spec (`docs/spec-v1.md`) sections 5a, 6, 7, 9 (with 9.6 and 9.7), 11a, 11b,
11c, 13, 13a, 14; `docs/briefs/stage-3b2.md` (all, with its section 13); this brief. Where this
brief and the spec differ, this brief wins for this stage; say so in your report.

## 0. The loop link and the scenario steps (spec 13a rule 4)

Link: workbook -> technician -> import, as it works on a real site. Caleb ran the full round trip
on 3b-2 and found what gets in the way: technicians discover locations on site but the workbook
refuses any location SARA does not know; a subsystem with no assets yet has no sheet; resolving
exceptions one click at a time does not scale; there is no way to hand a return back to the
technician; the asset list cannot be narrowed by location level.

No new scenario step turns green; steps 2 to 6 gain checks (section 7). Steps 7 and 8 stay
xfail. Build in this order, committing after each: section 1 (workbook), 2 (sheets), 3 (demo), 4
(fix once, accept routine), 5 (send back), 6 (asset filters), 7 (scenario), 8 (guide), 9 (tests
still missing).

Placement: branch `stage-3b3-field` from main at the commit that adds this brief. Never commit to
main, never push. Commit messages `stage 3b-3: <section> - <what>`. No new packages. No
`.importlinter` change is expected; if one is needed, stop and ask. Record each choice the brief
leaves open on the stage page when you commit it, not at the end.

## 1. Location cells warn, never refuse

1. Every location level column's data validation uses `errorStyle="warning"` (as the initials
   column already does), with error title `New location` and message `This location is not in
   SARA yet. Choose Yes to keep it; the coordinator confirms new locations on import.` The
   dropdown lists stay as they are (level 2 depends on level 1, and so on).
2. A typed level under a typed parent (a new building with a new room) must also be accepted by
   Excel: the dependent list of an unknown parent is empty, and the warning lets the value stand.
3. The Help sheet gains one line in the "adding" text: `A location not in the list: type it in
   and choose Yes. Your coordinator confirms it when the workbook comes back.`
4. Import is unchanged: a location SARA does not have is `new_location` (3b-2 section 4.3.3).
   This applies to existing rows (the technician moves an asset to a room SARA does not know) as
   well as new rows.
5. Bump nothing else in the format: `sara_format` stays 3. Golden files change; list why.

## 2. A sheet for every subsystem the site's rules cover

1. Today a subsystem gets a sheet only when the copy has assets in it (or the copy is allocated
   by subsystem). From now on a copy also gets a sheet for every subsystem that has at least one
   work order rule on the round's site valid during the round for one of the round's
   frequencies, even when the copy has no assets of it. A copy allocated by subsystem still gets
   only its subsystems.
2. Add `work_order_rules.api.covered_subsystems(site_id, frequency_ids, on) -> set[int]` (ids of
   the top-level class groups under which a valid rule's class group sits). Rounds may use it
   (spec 13, 3b-1). `on` is the round's start date, as for `covered_pairs`.
3. An empty sheet has the header rows, no asset rows and the usual 50 blank rows, with the
   class dropdown of that subsystem's classes. The Tasks sheet lists the tasks of every class
   under a covered rule for the covered frequencies, so a technician adding the first asset of a
   subsystem sees its tasks.
4. Sheet order stays alphabetical.

## 3. Demo data for every demo subsystem

1. Add two fictional subsystems to the demo: `Fire` with `Demo Smoke Detector` (no
   barcode, no variant, 15.00) and `Demo Fire Panel` (container, barcode, variant required,
   80.00); `Intercom` with `Demo Intercom Station` (no barcode, no variant, 20.00) and `Demo
   Intercom Master` (container, barcode, variant required, 55.00). Each gets task lists for 6M
   and 12M like the others, and service rate lines at its price for both frequencies and both
   variants where a variant is required.
2. The existing demo must not move: every asset, location, rule and ref the current generator
   makes for the existing three subsystems stays exactly as it is for `--seed 1` (same refs,
   classes, locations, values). Generate the new subsystems' records after the existing ones,
   from a separate random generator seeded from the seed (for example `Random(seed + 1000)`).
3. DEMO-S1: 6 Fire assets (one Demo Fire Panel with smoke detectors inside it), Fire rules for 6M and 12M covering the whole site, an Intercom rule for 12M covering the
   whole site, and no Intercom assets (so the copy shows an empty Intercom sheet). DEMO-S2: 4
   Fire and 4 Intercom assets with rules for both.
4. If a class group of the same name already exists (a coordinator made one), the demo reuses
   it rather than failing; `reset()` removes only the demo's own classes and records.
5. Golden files change (new sheets, classes, assets, rules); list why. Every earlier test stays
   meaningful: tests that counted demo records are updated to count by subsystem, not weakened.

## 4. Fix once, accept routine exceptions in one step

1. `returns.api.resolve(exception_id, action, user, picked_id=None, apply_to_similar=False) ->
   int` returns how many exceptions it resolved. With `apply_to_similar`, the same resolution is
   applied to every other unresolved exception of the same return with the same kind and the same
   message after the `{sheet} row {row}: ` prefix, where the action is allowed and, for `pick`,
   the picked id is a valid choice for it. Example: picking "Demo Manufacturer" for the written
   text "Demo Manufactuer" on one row resolves every row that wrote the same text; accepting a new
   location resolves every row that names the same path.
2. `returns.api.similar_count(exception_id) -> int`: how many other unresolved exceptions the
   resolution would also cover (the screen shows it).
3. `returns.api.accept_routine(return_id, user) -> dict` accepts every unresolved exception of
   the kinds `read_only_changed`, `new_location`, `unknown_initials`, `child_elsewhere` and
   `no_result`, and returns the count per kind. Every other kind (`class_changed`,
   `defect_on_pass`, `parent_unresolved`, `container_has_children`, `no_work_order`,
   `not_billable`, and anything stage 4 adds) always needs a decision of its own. Keep the
   routine kinds in one constant.
4. Both run inside `acting_user`; each resolved exception records who and when, as a single
   resolve does. Resolution re-checks rows as 3b-2 section 13.8 requires.
5. Screen: each exception's action buttons gain a checkbox `Also apply to {n} like this` when
   `similar_count` is above 0. The Exceptions panel gains a button `Accept routine exceptions
   ({n})`, which asks for confirmation showing the count per kind, then runs `accept_routine`.

## 5. Send a return back to the technician

1. `returns.api.send_back(return_id, user) -> int`: the return must be staged. It builds the
   annotated workbook (5.2), stores it on the return (`sent_back_file`), sets `sent_back_by` and
   `sent_back_at`, and then rejects the return exactly as `reject()` does (copy back to issued,
   same version, round status as 3b-2 section 13.14). Returns the return id.
2. The annotated workbook is the technician's own uploaded file, changed only in formatting and
   comments, never in any cell value, so it passes every 4.1 check when uploaded again:
   - First clear earlier annotations: remove every cell comment whose author is `SARA`, and set
     the fill of every cell on the subsystem sheets back to the fill of the same cell in the
     copy's issued workbook (`rounds.api.copy_info` file bytes); cells beyond the issued sheet
     get no fill.
   - Then, for each unresolved exception that has a row: fill the cell light amber (`FFF0C8`)
     and add a comment (author `SARA`) holding the exception message without the
     `{sheet} row {row}: ` prefix. The cell is the exception's column when it has one
     (`ReturnException.column_key`, new, the row-1 key of the cell the exception is about; blank
     when the exception is about the whole row), otherwise the row's asset ref cell (column A).
     Several exceptions on one cell share one comment, one message per line, in exception order.
   - Sheet protection, data validations, defined names, hidden sheets and the Meta sheet stay as
     uploaded. Save with openpyxl.
3. Every exception kind of 3b-2 section 4.4 is assigned its column where it is about one cell
   (for example `unknown_initials` -> `tech_initials`, `bad_value` -> the bad column,
   `new_location` -> the deepest typed level column, `unknown_manufacturer` -> the manufacturer
   column, `missing_required` -> the missing column). List the mapping in the guide.
4. Import ignores fills and comments: a re-uploaded annotated file stages exactly as the same
   file without annotations would.
5. Screen: an action `Send back to technician` on the return record screen (Coordinator and
   Admin), with a confirmation (`The return is rejected and the technician's file is marked with
   the {n} open exceptions. Continue?`). After it, the return's screen shows `Download the marked
   workbook`, which serves `sent_back_file` named `{original file name stem}_sent-back.xlsx`.
   Viewer gets 403 on send back and may download.
6. "Needs you" is unchanged (a sent-back return is rejected, not waiting).

## 6. Asset list: filter by each location level

The Assets list is still the Django admin until stage 4b (spec 11c.9 for the later screen).

1. Add four list filters, one per location level. Each lists the distinct values of that level
   among the assets already narrowed by the site filter and by the higher level filters, and is
   titled with the site's own level name (for example Building, Floor, Room) when one site is
   chosen. With no site chosen, the level filters do not show. A level the site does not use
   does not show.
2. Search covers asset ref, description, every location level, and the barcode field when the
   class has one.
3. The list shows the location as its full path (`Block A / Ground / Main`).

## 7. The scenario (`tests/e2e/test_round_trip.py`)

Keep every 3b-2 assertion; recompute counts that the new demo changes from the data (never
hard-code them again).

1. `test_2_round`: the workbook has a sheet per covered subsystem, including an Intercom sheet
   with no asset rows; the level columns' validations are warning style.
2. `test_3_technician`: the new asset row is put at a typed room that SARA does not have
   (`Block A`, `Ground`, `Plant Room`), and one existing asset (not the corrected-serial one) is
   moved to the same typed room.
3. `test_4_import`: the exceptions now include `new_location` on both those rows with the same
   message after the prefix. Then: `send_back()`; the return is rejected and the copy issued; the
   marked workbook has a SARA comment and amber fill on the AB/CD initials cell and on the typed
   room cells, and every cell value equals the uploaded file's; uploading the marked workbook
   stages a new return with the same exceptions (kind, sheet, row, message).
4. `test_5_review`: `similar_count` of one `new_location` is 1; resolving it with
   `apply_to_similar=True` resolves both. `accept_routine` resolves the rest that are routine and
   reports the count per kind. Any exception still open is resolved as before.
5. `test_6_approve`: the `Plant Room` location exists once; the new asset and the moved asset are
   at it; everything else as in 3b-2.

## 8. Guide

Update `docs/guide/return-review.md`: a section "Locations found on site", "Fixing many at once"
(apply to similar, accept routine, which kinds are routine and why the rest are not), and
"Sending a return back" (what the technician receives, the column mapping of 5.3, uploading it
again). Help keys for the new buttons point at these sections; `check_help` passes.

## 9. Tests you must add (beyond section 7)

1. A copy allocated by subsystem gets only its subsystems; a copy allocated by location gets
   every covered subsystem; a subsystem whose only rule has ended before the round gets no sheet.
2. `apply_to_similar` does not touch exceptions of another return, another kind, a different
   message, or one already resolved; a `pick` is not applied where the pick is not a valid
   choice.
3. `accept_routine` leaves every non-routine kind open, and approval is still refused while one
   is open.
4. Send back twice: annotate, re-upload, fix nothing, send back again: no cell carries two SARA
   comments, and a cell that was marked the first time but is now fine has its issued fill back.
5. A marked workbook opened and saved by openpyxl again still stages (no value or Meta change).
6. Demo: for `--seed 1` the refs, classes and locations of the existing three subsystems' assets
   equal those before this stage (compare with the 3b-2 golden data).
7. Admin level filters: with site DEMO-S1 chosen, level 1 offers Block A and Block B; choosing
   Block A narrows level 2 to Ground and Level 1.
8. Screens: Coordinator can send back, apply to similar and accept routine; Viewer gets 403 on
   each.

`make check` green; every module at 85% coverage or more.

## 10. Acceptance

1. `make check` green; the scenario shows steps 1 to 6 passed and 7, 8 xfailed.
2. Caleb types a new room in a generated workbook in Excel and Excel lets him keep it; a return
   sent back opens in Excel with the problem cells marked and commented (his check).

## 11. Report and record

- Stage page `projects/sara/stage-3b3` (project-record): plan, decisions (as you make them),
  deviations, questions.
- Final message: branch and last commit; `make check` summary (tests, per-module coverage);
  scenario result per step; golden files changed and why; anything not done and why; questions
  with your options.

## 12. Clarifications (from a dry run against the code, before the build started)

These win over sections 1 to 11 where they differ.

1. Marked cell: an exception with a blank `column_key` is marked on the row's first visible
   column (column C), never column A (hidden; new rows have no ref). The evaluator's findings
   carry the column key, not an index (today index 0 means both "first column" and "none").
   `new_location` uses the deepest non-blank level column of the row.
2. File name: add `Return.original_name` (blank allowed) and `stage_return(copy_id, data, user,
   file_name="")`; the upload view passes the uploaded file's name. When blank, the stem is that of
   `rounds_api.file_name(copy)`. Interface change: call it out in the commit (spec 11b.2), as for
   `resolve()` now returning an int.
3. Fix once: `resolve` writes every resolution first, then re-checks once. It returns 1 plus the
   number of similar exceptions resolved. Similar = same return, same kind, same message after the
   prefix, unresolved, on a row not skipped. `skip_row` is never applied to similar exceptions
   (several kinds have the same text on every row, for example `no_result`). `accept_routine`
   makes one pass; routine exceptions raised by its re-check (for example `child_elsewhere`
   after a location is accepted) stay open and show in the button's count. Its dict lists only
   kinds with a count above 0.
4. Covered subsystems: a rule counts when it is valid on `planned_start or date.today()`,
   whatever its scope. On the Tasks sheet, a class with assets on the copy keeps today's pairs; a
   class with no assets on the copy, under a covered subsystem the copy has a sheet for, gets every
   frequency a covering rule names (scope ignored; supersede applied per class).
5. Scenario: move `refs[7]` (the Not tested row) to `Block A / Ground / Plant Room`. Expected
   exceptions after the first upload: `unknown_initials` (refs[4]), `no_result` (refs[5]),
   `new_location` on refs[7] and on the new row; after the location is accepted, `child_elsewhere`
   on refs[7] if it has a parent. Update the counts that move (`changes` 2, `changed_assets` 2,
   `exceptions_left`, the number of returns, the new row's lookup without an asset); every other
   3b-2 assertion stays. Steps 5 and 6 use the re-uploaded return.
6. Demo: use the shipped top-level groups `Fire` and `Intercom` (no "Fire Detection"); `reset()`
   never deletes a class group. Asset numbering continues from 25 per site (serial, barcode,
   description). Parents are set explicitly (do not run `_assign_parents` again): DEMO-S1 one Fire
   Panel with 5 Smoke Detectors inside, all at `Block A / Ground / Main`; DEMO-S2 one panel with 3
   detectors, and one Intercom Master with 3 Stations inside. New assets follow the existing value
   rules (`client_asset_id` on S1, `date_installed` on non-containers). Rate lines use the
   existing formula (12M x 1.5, Large + 12.00), both variants for variant-required classes. Codes:
   work order `FIR` and `ICM`; subsystem `SS-FIR`, `SS-ICM`; class `AC-SMOK`, `AC-FIRE`, `AC-ICST`,
   `AC-ICMA`. Run `copy_presets_to_site` again after the new classes exist.
7. Test 9.4: before the second send back, resolve one exception (its cell gets the issued fill
   back) and leave the rest open.
8. Test 9.6: commit the current `tests/golden/demo_seed1.json` as
   `tests/fixtures/demo_seed1_3b2.json` before updating golden files, and compare with that.
9. Send back is allowed with no open exceptions (nothing marked). Exceptions on skipped rows are
   not marked. Resolutions are not carried into the re-uploaded return; say so in the guide.
10. Admin filters: level parameters are ignored when no site is chosen; choosing a level clears
    the lower ones; the existing exact-barcode search (container and its contents) stays.
11. Excel: under a typed parent Excel may accept a typed value with no alert at all; that meets
    1.2. Section 7.1 asserts the validation's error title and message directly (the golden files
    do not hold them). The Help line of 1.3 goes straight after the existing "To add a new asset"
    lines.
