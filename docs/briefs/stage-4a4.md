# Stage 4a4 brief: register import, SOR codes, billing summary

Read first, in full: spec (`docs/spec-v1.md`) sections 1, 5, 5a, 7, 10, 11c, 13 (4a3, 4a4), 13a,
14; `docs/briefs/stage-4a3.md` with its clarifications; this brief. Where this brief and the
spec differ, this brief wins for this stage; say so in your report and edit the spec in the same
commit as the code.

Decision (Caleb 2026-12-31): a contractor wins a site that already has an asset register in a
spreadsheet (often one big table per site, with dropdowns and formula columns). Today someone
rebuilds that sheet by hand for every site. In SARA: upload the spreadsheet once, map its columns,
fix what does not match, import; the site then has a register and SARA generates its round
workbooks. This reverses the earlier "no register spreadsheet import" (spec 14). The customer's
sales sheet is asset count x rate per class per work order; SARA gains the customer's Schedule
of Rates (SOR) code on rate lines and a grouped billing summary a customer template can fill.
Every workbook in this stage and its tests is fictional.

## 0. The loop link and the scenario steps (spec 13a rule 4)

Link: an existing spreadsheet register becomes a site's register; its round is generated,
returned, approved, billed, and goes out as the customer's handover and sales sheets.
Steps 1 to 10 stay green; new step 11 (section 7) turns green.

Build in this order, committing after each: 1 (import model), 2 (reading and mapping),
3 (resolve and preview), 4 (import and undo), 5 (screens), 6 (SOR, billing summary, location
path separators), 7 (scenario step 11), 8 (fixtures, docs, tests still missing).

Placement: branch `stage-4a4-import` from main at the commit that adds this brief (main will
then hold 4a3). Never commit to main, never push. Commit messages `stage 4a4: <section> -
<what>`, body naming the stage page `projects/sara/stage-4a4`. No new packages. Record each open
choice on the stage page in the same commit. Tests run in parallel (`make check`).

Out of scope: importing service history, defects or results; updating an existing site's
register from a spreadsheet (import only adds assets); creating sites, groups or fields from
the import (they exist first); csv; parsing values out of other cells' text.

## 1. Model (new module `sara.modules.register_import`)

1. `ImportMapping`: client (FK, CASCADE), name (unique per client), heading_row (positive int),
   gap_text (default `-`), timestamps. Saved mappings are reused for the client's next sites.
2. `ImportColumn`: mapping, heading (the heading text, trimmed, case kept; unique per mapping),
   target: `level1`..`level4`, `subsystem`, `class`, `client_group_code`, `client_class_code`,
   `field:<key>`, or `ignore`. A target other than `ignore` and `field:*` at most once per
   mapping; `level1` and `class` required before the mapping can be used (`Map a column to
   Level 1 and one to Class.`).
3. `ImportAlias`: mapping, kind (`class` | `list_value` | `manufacturer`), field key (for
   list_value), source text (as in the file, trimmed, compared case-insensitively), target id
   (AssetClass pk / ValueListItem value / Manufacturer pk). Unique per (mapping, kind, field key,
   source text). Remembered answers to "this spelling means that".
4. `ImportRun`: mapping, site (FK, PROTECT), file (FileField `register_imports/`), file name,
   sheet name, user, status (`staged` | `imported` | `undone`), counts JSON, skipped rows JSON,
   created at, imported at. Audit entries on every model as other setup records.
5. Add the module to `.importlinter` like the others. It creates assets and locations only
   through api functions of core (add `core.api.create_asset(site_id, location_id, class_id,
   values, user)` doing what returns approval does for a new asset, `clean_values` included, if
   no such function exists; returns approval keeps working unchanged).

## 2. Reading and mapping

1. Upload `.xlsx` or `.xlsm` (macros never run: read with openpyxl `data_only=True`,
   `read_only=True`). Choose client, site (existing site of that client), sheet (picker), heading
   row. Data rows: from the heading row + 1 to the last row with any value; a row with no value in
   any mapped column is skipped as blank. More than 5000 data rows: refuse (`The sheet has more
   than 5000 rows; split it.`).
2. Formula cells give their saved value. A mapped formula cell with no saved value counts once
   in a warning: `<n> formula cells have no saved value; open the file in Excel, save it, and
   upload it again.` (not an error).
3. A saved mapping of the client is picked automatically when every one of its required
   headings is present in the heading row; mapping is by heading text, never by column letter.
   The map screen lists every heading with three sample values and the target picker; unknown
   headings default to `ignore`. Saving the screen saves the mapping (new name or update).

## 3. Resolve and preview (nothing is written to the register before Import)

Each row is read into: levels 1..4, subsystem, class, codes, field values. Then:

1. Levels: trimmed; a blank level followed by a filled level becomes the mapping's gap_text;
   trailing blank levels stay blank. Blank level 1: row error `Level 1 is blank.`
2. Class: by name (case-insensitive, trimmed) among classes of the subsystem when a subsystem is
   mapped (subsystem matched by top-level group name), else among all classes (more than one
   match: row error `Class '<name>' is in more than one subsystem; map a Subsystem column.`).
   An alias answers first. Unknown (subsystem, class) pairs are listed once each with their row
   count and two answers: `Use class` (picker, saved as an alias) or `Create class` (name
   prefilled, group picker limited to the subsystem's groups). Unresolved pairs block Import.
3. Client codes: a mapped group or class code is compared with the client's ClientClassCode
   for that group or class: none yet -> listed as `New code` (created on Import); the same ->
   nothing; different -> row error `Code '<x>' differs from the client's code '<y>' for <name>.`
   Two rows giving one class two different codes: error on the later rows.
4. Field values: list fields and manufacturer values not found (case-insensitive) are listed
   once per (field, value) with row count and answers: `Use item` (picker, alias), `Add to the
   list` (list_value: a new item; manufacturer: a new Manufacturer). Other fields go through
   `clean_values` for the row's class; each problem is a row error with the row number, the
   heading and the message. A field that does not apply to the row's class: row warning,
   value dropped.
5. Barcodes (field role barcode): duplicate within the file -> row error on the later rows
   `Barcode <x> is already on row <n>.`; already on an asset of the client -> `Barcode <x> is
   already asset <ref>.`
6. Preview shows: rows read, blank rows skipped, assets to create per subsystem and class,
   locations to create (count, first 20 paths), new codes, new list items, new manufacturers,
   new classes, warnings, row errors (row, heading, message). Import is enabled when nothing
   unresolved remains and either there are no row errors or `Skip rows with errors` is ticked.

## 4. Import and undo

1. Import is one transaction: create classes, list items, manufacturers and codes answered in
   section 3; locations (get or create, left to right); then one asset per row (status active,
   SARA asset ref, location, class, cleaned values). Answers given as aliases are saved on the
   mapping. The run becomes `imported` with counts; skipped rows are stored.
2. `Download skipped rows`: an xlsx of the skipped rows as they were in the file (values only),
   plus a last column `Why skipped`.
3. Undo: while none of the run's assets is in a round copy and none has a result or defect,
   `Undo import` deletes the run's assets and the locations the run created that nothing else
   uses; classes, list items, manufacturers, codes and aliases stay. The run becomes `undone`.
   Otherwise refuse: `Assets from this import are already in a round; it cannot be undone.`
4. A 1500-row import with no errors completes in under 20 seconds on the test database (a
   test with a generated 1500-row file asserts it; bulk creates are allowed where audit entries
   are still written).

## 5. Screens (app shell, 11c rules; Setup > Import register; Coordinator and Admin)

`/register-import/`: list of runs (site, file, user, status, counts). Steps: Upload -> Map ->
Resolve -> Preview -> Import -> Result (counts, Download skipped rows, Undo, link to the site's
assets). Each step can go back. A staged run older than 7 days is shown as stale and can be
deleted. Viewers see nothing (menu, screens need `register_import.change_importrun`).

## 6. SOR codes, billing summary, location path separators

1. `RateLine.sor_code` (text, blank allowed, up to 50). BillingLine gains snapshot fields
   `sor_code` and `subsystem_name` filled when lines are made (old lines stay blank; no data
   migration). The Billing Report and its CSV show `SOR code` after the class.
2. Customer templates (4a3) gain kind `billing_summary`, scope `{round_id}`: one row per
   (client WO, subsystem, class, frequency, variant, unit price, SOR code) over the round's
   billing lines, per-asset lines only, sorted by client WO, subsystem, class, frequency months.
   Sources: `client_wo`, `contractor_wo`, `contract_number`, `subsystem`, `class`, `frequency`,
   `variant`, `sor_code`, `rate_description`, `count` (sum of qty), `unit_price`, `total` (sum
   of line totals). Header sources as billing plus `total` (sum of the rows). The `billing`
   kind gains source `sor_code`.
3. `location_path` (4a3) gains per-level separators: `path_separator_2`, `_3`, `_4` (the text
   put before level 2, 3, 4; blank field = the column's level separator). Empty levels and levels
   equal to the site's import gap text `-` are skipped together with the separator before them.
   Example: site `Site A`, separator after site `-`, before 2 `/`, before 3 `/`, before 4 a
   space; levels `B1`, `Ground`, `-`, `Cell 4` -> `Site A-B1/Ground Cell 4`.

## 7. Scenario step 11

`test_11_register_import(world)`, after step 10, through the api and one view request per screen:
1. A new site `DEMO-S3` of the demo client (levels Building, Floor, Area, Room), a work order
   rule and rate lines (with SOR codes) for it on the first contract.
2. Import `tests/fixtures/register_import.xlsx` (section 8): map, resolve (one misspelt class
   -> Use class; one unknown manufacturer -> Add; one condition value not in the list -> Use
   item; codes new), preview shows the duplicate barcode row error; tick skip; import. Assert
   counts, locations, gap text, codes, aliases saved, skipped rows file content.
3. Import the same file again for a second new site `DEMO-S4` with the saved mapping: no
   mapping work and no unresolved answers (aliases), every barcode refused as already an asset
   -> nothing to import; then undo the DEMO-S3 run is refused after step 4 below, allowed
   before (test the allowed case on a third throwaway run).
4. Plan a round for DEMO-S3, generate the workbook, return it all Pass, approve; billing lines
   carry SOR codes; fill a fictional `billing_summary` template: counts x rates and totals match
   an independent sum in the test; fill the 4a3 handover template with a per-level path:
   golden file matches.

## 8. Fixtures, docs, tests still missing

1. `tests/fixtures/register_import.xlsx`, built by a committed script: one sheet `Site Register`
   with a title row, headings on row 3 (Building, Floor, Area/Wing, Room, SubSystem, AssetType,
   Description, Manufacturer, Model, Barcode, Serial No., Condition Rating, Sub-System ID,
   Asset Class ID, Full Location, Defects, Login Details), about 40 rows in an Excel table,
   dependent dropdowns (`INDIRECT`) on AssetType, formula columns (IDs by lookup on a `Lists`
   sheet, Full Location by TEXTJOIN) whose cached values the script writes into the XML (openpyxl
   does not), one formula cell left without a cached value, rows with a blank Area/Wing and a
   filled Room, two blank rows, one duplicate barcode, one misspelt class, one unknown
   manufacturer, one condition value not in the list. Saved also as `.xlsm` (no macro part
   needed beyond the content type) for the upload test.
2. Docs: spec 10 and 13; guide page `Import a register` (prepare the file, map, resolve, gap
   text, skipped rows, undo, reusing a mapping).
3. Tests: each refusal and row error message; alias reuse; case-insensitive matching; undo
   refused and allowed; 5000-row refusal; the 1500-row timing; `.xlsm` accepted; formula
   warning. Coverage at or above 85% per module.

## Report

Last line `DONE-4A4`. Before it: commits, tests run, coverage per module, each spec or brief
divergence, each open choice you took.

## 9. Clarifications (dry run 2026-12-31; these win over sections 1 to 8)

1. Codes in step 11: the fixture's `Sub-System ID` and `Asset Class ID` values equal the demo
   client's codes, except the rows of the class created in the test (a new class code, listed as
   `New code`). Step 11 asserts no row error from codes and exactly that one new code.
2. Rate variant: add target `rate_variant` (free text, at most once). A row of a class with
   `rate_variant_required` and a blank variant gets row error `Rate variant is required for
   <class>.` The fixture gives every such row a variant the first contract prices.
3. Formula cells: read the sheet twice (`data_only=True` and `data_only=False`, both read-only,
   `reset_dimensions()` first). A mapped cell that holds a formula and has no saved value counts
   toward the 2.2 warning; a row whose only mapped values are such cells is not blank.
4. Rights: `Create class` is shown only with `core.add_assetclass`; `Add to the list` (list values)
   only with `core.add_valuelistitem`. Coordinators get `Use class` / `Use item`.
5. `ImportRun` stores `asset_ids` and `created_location_ids` (JSON). Undo uses only these; a
   location is used when an asset, a defect or a work order rule scope links to it.
6. Section 6.3: levels equal to `-` (literal) are skipped with the separator before them.
   `path_separator_2/_3/_4` are nullable: NULL = the column's level separator, empty text = no
   separator.
7. Step 11.3 replaced: the DEMO-S4 run shows every row as a row error; with skip ticked Import is
   disabled with `Nothing to import.` A third run (DEMO-S5, three rows of the fixture's first
   building given new barcodes in the test) is undone successfully. After 11.4 plans the round,
   undo of the DEMO-S3 run is refused with the 4.3 message.
8. Manufacturers follow spec 5 (lenient register, Caleb 2026-12-30): an unknown make is never
   blocking. Preview lists unknown makes as `New manufacturer (added on import)`, each with an
   optional `Use existing` answer that saves a core `ManufacturerAlias`. Remove `manufacturer`
   from `ImportAlias.kind`.
9. Classes: the core `AssetClassAlias` answers first, then the class name. `Use class` saves a core
   `AssetClassAlias` (global, as spec 5a). Remove `class` from `ImportAlias.kind`; `ImportAlias`
   holds list values only.
10. Creating assets: add `sara/core/assets.py` with `create_asset(site_id, location_id, class_id,
    values, user)` that runs `clean_values`, sets the ref, runs `full_clean()` (container barcode
    rule included) and saves. Returns approval is not changed in this stage.
11. Barcodes: a clash with an existing asset uses the `clean_values` message (active assets only,
    as it does); 3.5's own message applies only to duplicates within the file.
12. Class matching inside a subsystem: more than one class of that name in the subsystem -> row
    error `Class '<name>' is in more than one group of <subsystem>; use an alias.` A subsystem
    value matching no top-level group -> row error `'<x>' is not a subsystem.` Group codes
    belong to the subsystem (root group), as billing reads them.
13. Rate lines are per contract: step 11.1 sets SOR codes on the first contract's existing lines
    through `pricing.api.set_rate_line` (gains `sor_code`; `find_rate_line` returns it) and
    restores any line an earlier step deleted that DEMO-S3 needs.
14. Step 11.1 calls `class_api.copy_presets_to_site` as the demo does and sets level names
    Building, Floor, Area, Room.
15. The fixture's Condition column holds numbers 1 to 5 (section 10), one row `6` (not in the
    list). Numbers read from cells are compared as text without a trailing `.0`.
16. Case-insensitive list matching maps to the stored item before `clean_values`. A value equal
    to a retired item cannot be added: `'<v>' is a retired item of <list>; restore it in setup.`
17. Timing: cache field applicability per class during preview and import. If `bulk_create` is
    used, set refs and write `AuditEntry` rows explicitly.
18. Demo reset: add `register_import.api.delete_site_runs(site_id)` (files included) and call it
    from `reset()` before sites are deleted; `ImportRun.mapping` is PROTECT; reset also deletes
    classes created by import runs on demo sites. Add the module to the demo-via-api contract.
19. `.xlsm`: the fixture uses the content type
    `application/vnd.ms-excel.sheet.macroEnabled.main+xml`.
20. Billing: the CSV gains `SOR code` right after the class column; the on-screen report's line
    detail (where lines are listed) shows it after the class; summary tables are unchanged.
    `rate_description` comes from the line's rate line (added to `billing_api` line dicts).
    A test checks the BillingLine update guard still holds with the new fields.

## 10. Condition is a 1 to 5 scale (Caleb 2026-12-31)

The shipped Condition list becomes the industry 1 to 5 condition scale, 1 the best.
1. Items `1`, `2`, `3`, `4`, `5` in that order. The shipped `condition` field keeps its key; its
   label becomes `Condition (1-5)` and its help text `1 Very good, 2 Good, 3 Fair, 4 Poor,
   5 Very poor (1 is best).` The workbook's Help sheet shows that line under the Condition
   heading when the column is on any sheet.
2. A core data migration: when no asset value, round result value or evidence holds `Good`,
   `Fair` or `Poor` for the condition field, the three items are deleted and the five created;
   otherwise the five are added and the three retired (history keeps its values; no asset value
   is rewritten). Never touch a list other than key `condition`, nor items a user added. Test
   both paths.
3. A fresh install ships the five (update every test, demo value and fixture that uses `Good` /
   `Fair` / `Poor` for condition; the demo generator gives condition values 1 to 5).
4. Scenario step 10 (4a3) changes: set conditions `2`, `3`, `4` on the three assets; the
   handover's condition column has no value map and output type `number`; its golden file is
   regenerated and the diff is only those cells.
5. Customer words for the scale (e.g. `2 - Very Good`) are value maps on a customer template;
   SARA stores the number only.

## 11. Clarifications (second dry run against merged 4a3; these win over sections 1 to 10)

1. 10.2: the migration is `core/0023_condition_scale.py` and reads only `core.Asset.values`
   (values are stored as text, so round results and returned rows keep theirs whatever happens to
   the items; no dependency on any module). No asset holds `Good`, `Fair` or `Poor` -> delete the
   three items (a deliberate exception to "items are never deleted", for shipped items nobody
   used); otherwise retire them. Audit entries are not checked.
2. Per-level separators: each has a `Same as level separator` tick (stored as NULL). Unticked with
   an empty box = no separator. Copy to client copies the three fields.
3. `billing_summary` is treated like `billing` everywhere: needs `billing.view_billingline`,
   takes a round scope, is not an asset kind, and has no `field:` or `work_order:` sources.
4. Goldens: regenerate `tests/golden/round_seed1_copy1.json` and `round_seed1_copy2.json`; the
   diff is only the Condition label, Lists column Q (Q1 to Q5) and its defined name, and the Help
   lines. The Help sheet gets a line `Condition: ` followed by the field's help text, after the
   result lines. If step 10's golden does not change, that is correct (say so in the report).
   Step 11.4's handover fill has its own new golden file.
5. Update condition values only where they are condition values: `core/tests/test_admin_assets.py`,
   `core/tests/test_fields.py`, `returns/tests/test_api.py`, `tests/e2e/test_round_trip.py`.
   Leave value-map strings in customer_reports tests and `core/tests/test_migration_2b1.py`
   (historical) as they are; `returns/tests/test_values_migration.py` may need its expected
   items updated for the new migration.
6. Demo condition values are derived, not drawn from the random generator (asset index % 5 + 1),
   so the random stream and `demo_seed1.json` stay unchanged.
7. Header sources become kind-aware: `header_sources(kind)` and `TemplateHeaderCell.clean` check
   the template's kind; `total` is valid on `billing` and `billing_summary` only.
8. Billing: snapshot `rate_description` on BillingLine when lines are made (with `sor_code` and
   `subsystem_name`), not read live; line dicts gain `frequency_months`; the CSV column key is
   `sor_code`, placed after `class_name`.
9. `set_rate_line(..., sor_code=None)`: None leaves the stored SOR code unchanged; a string sets
   it. `find_rate_line` returns `sor_code`.

## 12. Repeated barcodes and barcode-required classes (Caleb 2026-12-31; wins over 2.5 where they meet)

Real registers reuse one barcode across many assets (the tag on a rack or controller copied to
everything in it), and some customers say per class whether an asset must carry a barcode.

1. `ClientClassCode.barcode_required` (boolean, default False), editable in the admin and shown
   in its list. Migration `core/0024_barcode_required` (after 0023). Import never sets it.
2. The import mapping gains `repeated_barcodes`: `refuse` (default; 2.5 behaviour unchanged) or
   `substitute`, and `substitute_column` (one of the file's mapped columns; required for
   `substitute`, else the mapping refuses with `Choose the column whose value replaces a repeated
   barcode.`). Both are saved with the mapping.
3. `substitute`: rows of the file with the same barcode (trimmed, case-insensitive) form a group.
   The keeper is the first row in file order whose class has `barcode_required` for the client;
   if none has, the first row. Every other row in the group: if its class has
   `barcode_required`, its barcode becomes its `substitute_column` value; otherwise its barcode
   is blank.
4. `substitute` also applies to rows with no barcode: a class with `barcode_required` gets its
   `substitute_column` value; otherwise it stays blank.
5. A required substitute value that is blank -> row error `Row <n> needs a barcode but
   <column heading> is blank.` A substitute value equal to another barcode in the file or on an
   asset of the client -> the 2.5 duplicate messages. A barcode already on an asset of the client
   is still refused in both modes.
6. Preview: `Barcodes changed: <n>` with the first 20 as `row <n>: <old or blank> -> <new or
   blank>`. Import stores every change on the ImportRun (`barcode_changes`: row, asset ref, old,
   new) and the run page offers `Barcode changes` as an .xlsx (columns Row, Asset ref, Old barcode,
   New barcode). Undo needs nothing extra.
7. Tests: unit tests for both modes, keeper choice (first row not required, second required ->
   second keeps), no-barcode rows, blank substitute, substitute clash. Step 11: the fixture gains
   a group of four rows sharing one barcode (classes: not required, required, required, not
   required) and one required-class row with no barcode, substitute column `Asset Ref`; set
   `barcode_required` on the two required classes first; assert the barcodes after import and the
   change list.
