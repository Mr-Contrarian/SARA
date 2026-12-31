# Stage 4a3 brief: customer report templates

Read first, in full: spec (`docs/spec-v1.md`) sections 1, 5, 7, 10, 11c, 13 (4a3), 13a, 14;
`docs/briefs/stage-4.md` and `docs/briefs/stage-4a2.md` with their clarifications; this brief.
Where this brief and the spec differ, this brief wins for this stage; say so in your report and
edit the spec in the same commit as the code.

Decision (Caleb 2026-12-31): customers issue their own Excel templates (an asset handover sheet,
a defect sheet, an invoice sheet) and expect them back filled in. SARA fills the customer's own
file instead of building a report of its own: the output is their document, with their title
block, instruction sheets, hidden list sheets, dropdowns, formulas and formatting untouched.
Every template in this stage and its tests is fictional; no real customer's template, heading
list or data may be used or committed.

## 0. The loop link and the scenario steps (spec 13a rule 4)

Link: an approved round, the register and the defects go out as the customer's own files.
Steps 1 to 9 of `tests/e2e/test_round_trip.py` stay green; new step 10 (section 8) turns green.

Build in this order, committing after each: 1 (model), 2 (sources), 3 (filler), 4 (generate
from the reports), 5 (editor screen), 6 (fixtures), 7 (docs), 8 (scenario step 10), 9 (tests
still missing).

Placement: branch `stage-4a3-templates` from main at the commit that adds this brief. Never
commit to main, never push. Commit messages `stage 4a3: <section> - <what>`, body naming the
stage page `projects/sara/stage-4a3`. No new packages (use the standard library `zipfile` and
`xml.etree.ElementTree` for the package work; openpyxl only to read sheet names and headings in
the editor, and in tests). Record each open choice on the stage page in the same commit. Tests
run in parallel (`make check`, `-n auto --dist loadfile`); keep new tests independent.

Out of scope: per-task readings or photo sheets; SARA writing formulas of its own; PDF; macro
workbooks (`.xlsm` is refused); a template's layout changing the reports' own pages or standard
exports; anything in 4b.

## 1. Model (new module `sara.modules.customer_reports`)

1. `CustomerTemplate`: client (FK Client, PROTECT), name (unique per client), kind
   (`round_handover` | `asset_register` | `defects` | `billing`), file (FileField,
   `customer_templates/`), sheet_name, first_data_row (positive int, at least 2), active,
   version (int, +1 each time the file is replaced), timestamps. Audit entries on create, edit,
   file replace and delete, as other setup records.
2. `TemplateHeaderCell`: template, cell (A1 reference, unique per template), source key (blank
   when fixed text), fixed_text, output type.
3. `TemplateColumn`: template, column letter (unique per template), source key (blank = SARA
   writes nothing), fixed_text, value_map (JSON object: SARA value -> customer word), output type
   (`text` | `number` | `date`), and for the source `location_path` the options in 2.4.
4. Saving refuses: a source key not valid for the template's kind (`'<key>' is not a source of
   a <kind label> template.`); a column letter or cell outside A..XFD / A1 form; a source and
   fixed text on one row (`Choose a source or fixed text, not both.`); an `.xlsm` or non-xlsx
   file (`Upload the customer's template as an .xlsx file (macro workbooks are not supported).`);
   a sheet name not in the file (`The file has no sheet '<name>'.`).
5. Add the module to `.importlinter` like the others (source of `modules-use-api-only`; its
   models and admin forbidden to other modules). It reads other modules through their `api`
   only; add api functions where it needs data.

## 2. Sources

A fixed registry per kind (key, label, group for the picker); the editor lists only the kind's
keys. Values are what SARA holds; blank when SARA holds nothing.

1. Asset sources (round_handover, asset_register; on defects, of the defect's asset): `asset_ref`,
   `barcode` (field with role barcode), `client_asset_id` (role client asset id), `class`,
   `class_group` (the class's group), `subsystem` (top-level group), `client_class_code`,
   `client_group_code`, `manufacturer` (name), `field:<key>` for every active field (label shown
   as the field label), `status` (`active` / `removed` / `replaced`), `site_code`, `site_name`,
   `level1` .. `level4` (location name at that level), `location_path`, `client_name`,
   `work_orders` (every client WO covering the asset, joined with `, `), `work_order:<frequency
   code>` (the client WO for that frequency).
2. Round sources (round_handover only, from the asset's result in the round): `result`,
   `serviced_yes_no` (`Yes` for Pass and Fail - defect raised, else `No`), `defect_yes_no`
   (`Yes` when the round raised a defect on the asset, else `No`), `date_serviced`,
   `technician_names` (names, joined ` / `), `technician_initials`, `tech_notes`,
   `round_period`, `frequencies` (codes serviced, joined `, `), `contract_number`,
   `contract_name`, `is_new` (`Yes` when the result is New asset). `last_serviced` is an
   asset_register source.
3. Defect sources: `defect_id`, `description`, `severity_label`, `severity_rank`, `defect_status`,
   `needs_inspection` (Yes/No), `labour_required`, `material_required`, `plant_required`,
   `raised_date`, `round_period`, `round_work_orders` (the client WOs of the defect's round
   covering its asset), `contract_number`, `contract_name`, and every asset source (blank when
   the defect has no asset; `location_path` falls back to the defect's own location).
4. `location_path` options on the column: include site name (default yes), separator after the
   site (default `-`), separator between levels (default `/`). Example: `Demo Site One-Block
   A/Level 1/Plant Room`.
5. Billing sources (one row per billing line, in the Billing Report's order): `contract_number`,
   `client_wo`, `contractor_wo`, `asset_ref`, `class`, `frequency`, `description`, `quantity`,
   `unit_price`, `line_total`, `kind` (per asset / lump sum).
6. Header sources (header cells): `client_name`, `site_name`, `site_code`, `contract_number`,
   `contract_name`, `round_period`, `work_orders` (the distinct client WOs of the rows),
   `date_serviced` (latest of the rows), `report_date` (today), `row_count`. A header source
   with more than one distinct value over the rows writes `Various` (`work_orders` included).
7. Value map: applied to the source value as text, exact match after trimming; an unmapped value
   is written as is. Output type `number` writes a number when the (mapped) value parses as one,
   else the cell is left empty and the row's value is listed in the fill report (3.8); `date`
   writes an Excel serial date so the template's own date format applies.

## 3. Filler

`customer_reports.api.fill(template_id, scope) -> (bytes, report)`; scope per kind: round_handover
`{round_id}` (approved rounds only: `Round <label> is not approved yet.`), asset_register
`{site_id, contract_id=None}`, defects (the Defect Report's filters, same names and defaults),
billing `{round_id}`. Rows sort as the matching report (handover: location path, asset ref).

1. Package-level edit: the output is the template's zip package with only these parts changed:
   the filled sheet's XML, the XML of a table on that sheet (its `ref` and `autoFilter ref`),
   and `xl/workbook.xml` (only `calcPr fullCalcOnLoad="1"`). Every other part is byte-identical
   to the uploaded file (other sheets, styles, shared strings, defined names, hidden sheets,
   data validation extension lists). Do not load and save the workbook with openpyxl: it drops
   extension lists (cross-sheet dropdowns) and rewrites every part.
2. Text is written as inline strings (`t="inlineStr"`) so shared strings stay untouched. Each
   written cell keeps the style index (`s`) of the template's cell at that position, else of the
   same column in `first_data_row`.
3. Header cells are written in place, style kept.
4. Rows are written from `first_data_row` down, one per row of data. A template row already
   present is edited in place: mapped cells set, other cells (formulas included) untouched.
5. A column whose cell in `first_data_row` holds a formula is a formula column: SARA never writes
   it, and the editor shows it as `Formula (kept)`.
6. When there are more rows of data than template rows in the data area: the last template data
   row is copied for each new row with its styles and formula cells (structured references as
   is; A1 references without `$` before the row number shift by the row offset; cached `<v>`
   values dropped); a table on the sheet whose range covers the data area grows to the last
   written row; the sheet's data validation and conditional formatting ranges that cover the
   template's data rows grow the same way, extension lists included.
7. Fewer rows than template rows: the remaining template rows stay as in the template.
8. Fill report: rows written, the table resize if any, and each value not written (number type
   that did not parse; a value longer than 32767 characters), shown on screen after download
   and stored with the audit entry.
9. File name: `<template name>_<site code or client code>_<period or date>.xlsx` (spaces and `/`
   to `-`).

## 4. Generate from the reports

Each of the four report pages (Assurance, the round page's actions for round_handover; Asset
Register; Defect Report; Billing Report) gains `Customer template` with the client's active
templates of that kind and `Fill`. Permissions follow the report's export (billing: Coordinator
and Admin only). No template for the client: the control is not shown.

## 5. Editor screen (app shell, 11c rules; not the Django admin)

`/customer-reports/` (menu: Setup > Customer templates; Coordinator and Admin): list by client
with kind, version, active. Upload: client, name, kind, file; then the sheet (picker of the
file's sheet names) and the first data row. The edit screen shows one row per column from A to
the last non-empty cell of the heading row (`first_data_row - 1`), each with the heading read
from the file, then source (grouped picker), fixed text, value map (`SARA value = customer word`
per line), output type, `location_path` options when chosen; formula columns read-only.
Header cells: add row at the foot (cell, source or fixed text, type). Actions: Replace file
(version + 1, mappings kept by letter, headings re-read), Copy to client, Deactivate, Preview
(fills from a chosen approved round, site or filter and downloads). Saves refuse with the 1.4
messages beside the field.

## 6. Fixtures (fictional, committed; built by a script in `tests/fixtures/`)

1. `customer_handover_template.xlsx`: sheets `Version` (text), `Instructions` (text),
   `Asset Data` (to fill), `Lists` (hidden: a status list `In service, Out of service, Faulty,
   Disposed` and conditions `1` to `5`). On `Asset Data`: title in A2; labels in
   A4:A6 (`Job title`, `Contractor`, `Visit date`) with values to fill in B4:B6 (merged B:D);
   B8 a formula joining B5, B4 and B6; band text in AE9; headings in row 10, 36 columns
   including at least four pairs `X` / `Updated X` and eight customer-only columns at the end;
   first data row 11 styled (a `yyyy/mm/dd` date column); a dropdown on the status column using
   `Lists` written as an x14 extension list (raw XML, as Excel writes cross-sheet lists); a
   defined name.
2. `customer_defects_template.xlsx`: sheets `Instructions`, `Defects`, `List` (hidden). On
   `Defects`: header labels A4:A7 (`Job number`, `Date`, `Agreement`, `Location`) with B4:B7 to
   fill; an Excel table `DefectTable` A9:P12 (headings row 9, three data rows) with three
   formula columns using structured references (labour cost, material cost, total) and currency
   formats, and a list validation on the severity column.
3. The build script and both files are committed; tests never write into `tests/fixtures/`.

## 7. Docs

Spec 10 and 13 describe templates; a guide page `Customer templates` (how to blank a customer's
template, choose the sheet and first row, map columns, header cells, value maps, `Various`).

## 8. Scenario step 10

`test_10_customer_templates(world)`, after step 9, through the api and one view request each:
1. Handover template for the demo client: header B4 fixed `Demo asset capture`, B5 fixed
   `Demo Services`, B6 `date_serviced` (date); columns mapped for asset_ref, barcode (into the
   `Updated` column of a pair, the original column left blank), class, description field,
   location_path (site name, `-`, `/`), level1, level2, level3, condition field (value map
   `Good = 2`, `Fair = 3`, `Poor = 4`, number), manufacturer, model, serial, date_installed
   (date), status (value map `active = In service`), serviced_yes_no, defect_yes_no,
   technician_names, fixed `Demo Services` vendor column; customer-only columns unmapped.
   Fill from the step 4 approved round: one row per asset in the round, sorted; golden file of
   the normalised sheet (every cell's value or formula, rows 1 to the last written) matches;
   every other package part is byte-identical to the fixture; the x14 dropdown still exists and
   covers the written rows.
2. Defects template: B4 `work_orders` (more than one, so `Various`), B5 `report_date`, B6
   `contract_number` (`Various` when the filter spans contracts), B7 `site_name`; columns
   barcode, description, manufacturer, model, location_path, severity_label mapped to the
   customer's words, labour_required. Fill with the Defect Report's default filters for DEMO-S1
   (more than three defects: raise more in the test if needed): the table grows to the last row,
   formula columns are copied with structured references unchanged, the severity validation
   covers the new rows, golden file matches.
3. Viewer cannot fill a billing template; Coordinator can.

## 9. Tests still missing

Coverage at or above 85% per module. A test for each refusal message; A1 reference shifting
(`=SUM(Q10,T10)` on row 12 becomes `=SUM(Q12,T12)`, `$Q$10` unchanged); a number value that does
not parse appears in the fill report; `Various`; Replace file keeps mappings by letter.

## Report

Last line `DONE-4A3`. Before it: commits, tests run, coverage per module, each spec or brief
divergence, each open choice you took.

## 10. Clarifications (dry run 2026-12-31; these win over sections 1 to 9)

1. Step 10 fills from the first-contract round `world['round_id']`, approved in step 6.
2. A round_handover has one row per RoundResult of the round (assets with no result are left
   out; the removed and the new asset are rows).
3. Package writing: read with ElementTree; write by string splicing. Keep the original bytes of
   the sheet part outside `<sheetData>`, `<dimension>`, `sqref` attributes, `<xm:sqref>` text,
   and in the table part outside `ref` attributes. Serialise only new or changed `<row>`
   elements, with the prefixes of the original. Never re-serialise a root element; never call
   `register_namespace`. "Byte-identical" means the decompressed bytes of each other part, zip
   entry order kept. `calcChain.xml` stays unchanged (fullCalcOnLoad rebuilds it).
4. Data area: from `first_data_row` to the table's last row when a table covers
   `first_data_row`, else to the last row with any cell value or formula (styled empty rows do
   not count). When more rows are needed and a non-empty row lies below the data area, refuse:
   `The template has content below row <n>; move it or add rows to the template.`
5. Billing sources: `description` is the class name, plus ` (<variant>)` when the line has one;
   the quantity key is `qty`. Rows in `billing_api` line order (the CSV order), lump-sum lines
   included.
6. Each fill saves a `TemplateFill` row (template, template version, user, scope JSON, fill
   report JSON, created); its create entry is the audit entry. The fill report is shown on the
   fill screen after the download starts.
7. Defects scope keys are the report builder's: `{site_id, contract_id=None, group_id=None,
   building='', status='open', max_rank=None}`; add `reports.api.defect_ids(site_id, **filters)`
   returning ids in the Defect Report's order, and use it.
8. New api functions as needed, named in the commit: e.g. `returns.api.round_result_details(
   round_id)` (technician names, tech notes, frequency codes, values, date serviced, result).
   Existing ones to use: `work_order_rules.api.asset_work_orders` (handover: the round's
   contract, frequencies and planned start, as Assurance does; register: as the Asset
   Register does), `returns.api.result_work_orders` for `round_work_orders`,
   `returns.api.last_serviced`. `manufacturer` is `Asset.value("manufacturer")` (a name).
9. Where fills start: no module imports `customer_reports` except the demo. It owns one screen
   `/customer-reports/fill/` (template picker limited to the scope's client and kind, then the
   scope: an approved round, a site (+ contract), or the Defect Report filters). The four report
   pages show a `Customer template` link to it with their current scope in the query string
   (a URL, no import); the round page gets nothing.
10. Viewers cannot fill or edit templates (menu entry, editor and fill screen need
    `customer_reports.change_customertemplate`; Viewers hold view permissions only).
11. Demo reset: add `customer_reports.api.delete_client_templates(client_id)` (files included)
    and call it from `reset()` before the client is deleted; add the module to the demo-via-api
    import contract.
12. Formulas in copied rows: shared formulas (`t="shared"`) are expanded on copied rows to the
    master's formula shifted to the row; array formula `ref` attributes shift; table
    structured references are copied as is.
13. Range growth: grow only ranges (in `sqref`, `xm:sqref`, conditional formatting including
    `x14:conditionalFormattings`) whose last row is the template's last data row; each part of
    a multi-range `sqref` separately; never change whole-column ranges or ranges reaching row
    1048576. A table totals row moves down with the table. `<dimension>` is updated.
14. Fixtures must look like Excel output: the build script writes the workbook with openpyxl,
    then edits the sheet XML to add `mc:Ignorable="x14ac xr xr2 xr3"` with those namespaces
    declared, `x14ac:dyDescent` on rows, `xr:uid` on the worksheet, one shared formula in the
    defects table, and the x14 extension list as the last child of `<worksheet>`. A test opens
    each fixture with openpyxl and checks the raw XML holds these.
15. Goldens go in `tests/golden/` with `--update-golden`. Normalise asset refs with the
    `rounds/normalise.py` tokens; replace dates and defect ids with tokens.
16. Step 10 data: set conditions on three of the round's assets (Good, Fair, Poor) before the
    fill so the value map and number type are exercised; raise at least two more open defects at
    DEMO-S1 so the defects table (three rows) must grow.
17. Sources: `defect_id` is the pk, `raised_date` is `created_at` (date), `severity_label` is
    the level's name; on defects the header `work_orders` comes from `round_work_orders`; a
    blank value does not count as distinct for `Various`; when every value is blank the header
    is left blank. `status` is the raw value (`active`); `work_orders` joins `<freq>: <WO>` with
    `; ` as the Asset Register does.
18. Inline strings carry `xml:space="preserve"` when they start or end with a space; control
    characters other than tab and newline are dropped (listed in the fill report). Date serials
    count from 1899-12-30; stored ISO date strings are converted.
19. Refusal message article: `'<key>' is not a source of the <kind label> template kind.`
