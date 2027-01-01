# Stage 4a5-2 brief: reference sheets in, tidier imports, defect category, asset filters

Agreed by Caleb 2027-01-01 (design calls 1.3, 2.2-2.4, 4.1 and 1.4 confirmed by Caleb; chain approval while away; scope items agreed earlier the same day; the rate
card import moved to stage 4c). Stage page: `projects/sara/stage-4a5-2`. Base: branch
`stage-4a5-1h-row-preview` (not yet merged; 1g and 1h merge first). Branch: `stage-4a5-2-reference`.
Boundaries: `.importlinter`. New module `reference_import` gets its own contracts: it imports core,
`register_import.api` (the file reader, as completed_import already does) and `class_library.api`
(`set_task_list`/`get_task_list`; add any needed function there, never touch class_library models
directly), nothing else; no module imports reference_import. Every other change stays in the module
that owns it (missing-details list in customer_reports, defect category in core/rounds/
completed_import/returns/customer_reports each through their own api). No contract is loosened, spec sections 10, 11a, 11c, 13, 13a.

Loop link: a coordinator loads a client's classification sheet and a job plan sheet without typing them,
maps a completed workbook on one short screen, records a defect category, and finds assets by class,
make or text. Scenario step 15.

Real files these must handle (shapes only; the grader checks them; fictional data in tests):
- Classification sheet, heading row 1: `Asset Class Structure ID, System, Sub-System, Asset Type,
  Group (Y/N), Barcode (Y/N), Qty UoM, Capacity UoM, Make, Model, Serial No. , Asset Description,
  Remarks` (note the trailing space in `Serial No. `); ~95 rows; a subsystem row has the code and
  subsystem but a blank Asset Type; Y/N cells, some blank; names do NOT match SARA's names (e.g.
  `Access Control Systems` vs `Access Control System`, `Card Reader` vs `Reader`).
- Job plan sheet, heading row 20 (title rows above): `SubSystem, Asset Type, Maintenance Type, SOR,
  TaskNo, Task Description, Active Task`; ~315 rows; Maintenance Type `3 Monthly`, `6 Monthly`,
  `Annual`; Active `Yes`/`No`; task text up to ~1,400 characters with line breaks; asset types do
  NOT match SARA classes one to one (`Controller/Expanders` covers SARA's Controller and Expander;
  `Camera` covers `Camera – PTZ` and `Camera – Static`; some have no SARA class at a site).

Work in sections, one commit each (section 7 tests go with each section).

## 1. Classification sheet import (new module `reference_import`)

1. Model changes (core `ClientClassCode`): `make_required`, `model_required`, `serial_required`,
   `is_group` (booleans, default False). Admin shows them.
2. Screen `Import a classification sheet` (menu: Setup; perm `core.change_clientclasscode`): choose
   client, upload .xlsx, sheet (all sheets listed, 4a5-1c behaviour), heading row, then map columns to:
   code (required), subsystem, asset type, barcode Y/N, group Y/N, make Y/N, model Y/N, serial Y/N
   (each optional, pre-picked by heading text, case-blind, trimmed). Y/N read as `Y`/`Yes`/`True` ->
   true, `N`/`No`/blank -> false.
3. Matching is by CODE only (trimmed, case-blind) against the client's ClientClassCode rows: names are
   shown for reading, never matched. Preview: (a) codes in the file and in SARA with the flags that
   change (`ACBOOMGATE: barcode N -> Y`), (b) codes in SARA not in the file, (c) codes in the file not
   in SARA (listed as `not used by any class yet`; no class is created). Apply writes only (a), in one
   transaction, one audit entry per changed row; result page shows counts.
4. Missing required details: the customer report fill (handover and asset register kinds) adds to its
   fill report `Missing required details: <n> assets` and a downloadable list (asset ref, site ref if
   any, class, missing: barcode/make/model/serial) for assets whose class code (or its subsystem's
   group code when the class has none) requires a detail the asset lacks. The filled rows are not
   changed and nothing blocks the fill. Barcode uses the existing `barcode_required`.

## 2. Task list import (module `reference_import`)

1. Screen `Import task lists` (menu: Setup; perm `class_library.add_tasklist`): choose client, one or
   more of its sites, upload, sheet, heading row (4a5-1c behaviour), map columns: subsystem, asset
   type, frequency, task number, task text (required), active (optional; blank = active).
2. Resolve step:
   - each distinct frequency text -> a Frequency select, pre-picked: `<n> Monthly`/`<n> Month(s)` ->
     the frequency of n months; `Annual`/`Annually`/`Yearly` -> 12 months; `Weekly`/`Fortnightly` no
     pre-pick; `leave out` allowed.
   - each distinct (subsystem, asset type) -> zero or more SARA classes (checkbox list of the classes
     under the subsystem whose name matches the subsystem text after normalising case, spaces, a
     trailing `s`, and the word `System(s)`; if no subsystem matches, all classes grouped by
     subsystem). Pre-tick a class whose normalised name equals the asset type, or whose name starts
     with it (`Camera` -> `Camera – PTZ`, `Camera – Static`), or each part of a `/`-split
     (`Controller/Expanders` -> `Controller`, `Expander`). Nothing ticked = left out.
   - the choices are saved per client (model `TaskImportMapping`: client, source subsystem, source
     type, classes; and source frequency text -> frequency) and pre-filled next time.
3. Preview per site: for each (class, frequency) the task count, and whether it is `new`, `replaces
   <n> tasks`, or `unchanged`; inactive rows left out (count shown); rows with blank task text or
   unmapped type/frequency listed as left out with the reason. Tasks ordered by task number (numeric,
   then text), duplicates by (type, frequency, task number) keep the first and are listed.
4. Apply: writes site TaskLists (`tasks` = the ordered task texts, line breaks kept); an existing
   list for the same (site, class, frequency) is replaced only if `Replace existing lists` was ticked
   (default unticked: left as is and counted). One transaction; audit entry per list; result counts.
   A class mapped from two source types gets the tasks of both, in source order.
   One to many is the normal case (Caleb 2027-01-01): a source type mapped to several classes
   (`Controller/Expanders` -> Controller and Expander) writes the SAME ordered tasks to each of those
   classes' site lists, so every class quoted under that job plan line carries its task list.

## 3. Tidier import map screens (register_import and completed_import)

1. Completed import targets are grouped (`<optgroup>`): `Round results` first (result, tech
   initials, date serviced, tech notes, defect description, severity, defect category, material,
   labour, plant, needs inspection, work order columns), then `Register details (compared, changes
   need your accept)`. Register import offers no round-result targets.
2. Both map screens: `Hide ignored columns` toggle, on by default; when on, headings mapped to
   Ignore are folded into a `<details>` `Show <n> ignored columns` (still editable). A new mapping
   (no saved one) pre-picks targets by heading text; anything not pre-picked is Ignore.
3. Site asset ref chosen once (completed import): the top `Site asset ref column` select is removed;
   the heading mapped to the site asset ref field (the Field whose role is site asset ref) is the
   match key, labelled `Matches rows to assets` beside its select. Pre-pick the heading whose text
   equals that field's label. Saved mappings migrate (data migration: `site_ref_heading` becomes that
   heading's target; the column then drops). No such field and no mapping to it: the existing error,
   reworded `Map one column to <field label>: it matches rows to assets.`

## 4. Defect category

1. Contract gains `defect_category_list` (FK ValueList, null): the list the contract's defects pick a
   category from. Defect gains `category` (text, blank).
2. Copy/workbook: a `Defect category` column after severity when the round's contract has a list
   (list validation in the workbook as for severity; not otherwise). Completed import target
   `defect_category` (Round results group). Return review: a value not on the list is `bad_value`
   (4a5-1e pick-a-value form works for it); blank is allowed.
3. Customer report sources for defects gain `Defect category`; the defect panel and defect admin show it.
4. Install opt-in / data: no list is created by code; the guide says how to add one (example:
   Equipment Reliability, Statutory Compliance, Non-Conformance, Safety Related, Recommendations).

## 5. Register import resolve: apply to all, create a subsystem

1. Each section of the resolve step (classes, list values, makes) gets an `Apply to all` control: a
   select of the section's actions plus a button that sets every row of the section that has that
   action to it (client-side script, no request; rows keep their own select for changes). Works with
   scripts off by doing nothing (the per-row selects remain).
2. An unknown subsystem row offers `Create subsystem <name>` (top-level ClassGroup with that name) as
   an action, beside map to an existing one; classes under it can then be created in the same resolve
   pass. Names compare case-blind, trimmed; an existing name is never created twice.

## 6. Asset register filters (reports asset_register)

Add filters: class (classes of the chosen group, or all, labelled `Subsystem / Class`), make, model
(contains, case-blind), barcode (`any`/`has one`/`blank`), and a text box matching asset ref, site
asset ref, description and serial (contains, case-blind). Filters combine; the Excel export and
customer template fill use the same filtered rows; page stays under 2 s for 2,000 assets.

## 7. Tests and scenario

1. Tests per section: flag mapping and Y/N reading, code-only matching and the three preview lists,
   missing-details list; frequency pre-picks, class pre-ticks (`Camera`, `Controller/Expanders`,
   normalised subsystem), saved mapping reuse, ordering, duplicates, inactive, replace vs keep; optgroups,
   hide-ignored fold, site ref chosen once and the saved-mapping migration; defect category through
   copy, import, review, defect, report source; apply-to-all markup and create-subsystem; each filter.
2. Scenario step 15 (`test_15_reference_sheets`): import a fictional classification sheet (names
   differing from SARA's) and a fictional job plan sheet with a title block above heading row 5, map
   `Camera` to two classes and `Controller/Expanders` to two classes, apply; both classes of each carry
   identical task lists; the next copy's Tasks tab shows the imported tasks in order; a
   completed import maps with the site ref chosen once; a defect category flows to the defect report.
3. `make check` green (`-n auto`), coverage floors held, `lint-imports` green, `check_help` green
   (guide sections for both new screens and the filters), `makemigrations --check` clean.
