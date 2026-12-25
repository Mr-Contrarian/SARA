# Stage 2b-2 brief: the workbook follows the user-defined model (format 2)

Agreed by Caleb 2026-12-26 ("start on 2b 2"). Written by Wintermute from `docs/spec-v1.md`.
Read first, in full: spec sections 5, 5a, 7, 7a, 11a, 11b, 11c, 13, and the Stage 2 and 2b-1
briefs (both still apply where this brief does not replace them). Where this brief and the spec
disagree, stop that item and ask Caleb.

Branch: `stage-2b2-workbook` from `stage-2b1-model` (20a96bf), then `git merge main`. Never
commit to `main`, never push. Budget: about 5 hours. Report when `make check` is green or when
blocked.

Stage 2b-1 changed the model and kept the Stage 2 workbook. This stage changes the workbook to
follow the model: site-named location levels, columns from the field library, the parent
barcode column, Value List dropdowns and filter buttons. The workbook format becomes version 2
(Meta `sara_format` = `2`). Stage 3 reads format 2 back, and the grader opens it cell by cell,
so every name, position and formula below is exact. Anything this brief does not restate stays
as in the Stage 2 brief section 4.

## 1. Scope and placement

- Rounds code stays in `sara/modules/rounds/`; demo changes in `sara/demo/`. One small core
  change (section 2.3). rounds may still use only core and `class_library.api`.
- No new packages. No macros, no VBA, no formulas in data cells.
- The round golden files change in this stage (format 2). Regenerate them with
  `pytest --update-golden`, and say so in your report. `tests/golden/demo_seed1.json` changes
  too, because of the demo changes in section 6.

## 2. Model changes

### 2.1 Template columns (`sara/modules/rounds/models.py`)

- `TemplateField.key` loses its fixed choices (`TemplateField.Key` is removed). It becomes
  CharField(60). A valid key is a core column key (below) or the key of a Field in the library
  (active or retired). `clean()` refuses anything else with a message containing
  "unknown column key".
- `TemplateField.label` may be blank. A blank label means "use the default label": the site's
  level name for level columns, the Field's label for Field columns, and the default label
  below for the other core columns.
- New `TemplateField.read_only` (BooleanField, default False). These keys can never be
  read-only: `subsystem`, `result`, `defect_description`, `defect_severity`, `tech_initials`,
  `date_serviced`. The refusal message contains "cannot be read-only".
- `LOCKED_KEYS` (can never be hidden) becomes `level1`, `subsystem`, `asset_class`, `result`.
  The refusal message still contains "cannot be hidden".

The core columns, in default order, with their default labels:

1. `level1` (the site's level 1 name)
2. `level2` (the site's level 2 name)
3. `level3` (the site's level 3 name)
4. `level4` (the site's level 4 name)
5. `subsystem` (Subsystem)
6. `asset_class` (Asset class)
7. `parent_barcode` (Parent barcode)
8. `rate_variant` (Rate variant)
9. `result` (Result)
10. `defect_description` (Defect description)
11. `defect_severity` (Defect severity)
12. `tech_initials` (Tech initials)
13. `date_serviced` (Date serviced)

In this brief, the round-entry columns are `result`, `defect_description`, `defect_severity`,
`tech_initials` and `date_serviced`.

### 2.2 Migration `rounds 0003`

The migration changes every existing TemplateField:
- `building` becomes `level1`, `level` becomes `level2`, and `area` becomes `level3`.
- It adds `level4` right after `level3`, and `parent_barcode` right after `asset_class`. Both
  are added not hidden and not required.
- It renumbers each template's `order` 1..n, keeping the order the columns were in.
- Where a label equals the Stage 2 default label of the row's original key, it sets the label to
  "". The Stage 2 defaults are the old `TemplateField.Key` labels, such as "Building".
- Field-library keys (`description`, `manufacturer`, `model`, `serial`, `barcode`, `condition`,
  `notes`) are already Field keys and stay as they are.
- Template versions do not change. The migration must be reversible: the reverse turns
  `level1`/`level2`/`level3` back into `building`/`level`/`area`, deletes `level4` and
  `parent_barcode`, and restores the old default labels.

Old migrations stay untouched.

### 2.3 Site level names (core)

`Site.clean()` also refuses level names with a gap, where a blank name is followed by a named
level. The message is "Level names are filled left to right with no gaps." A level whose name
is blank is unused on that site (spec 5a.2).

## 3. API changes (`sara/modules/rounds/api.py`)

1. `catalogue_keys()` is replaced by `column_keys() -> list[str]`. It returns the 13 core keys
   in default order, then the key of every active Field, ordered by (order, key).
2. `default_template(contract_id)` creates "Default" version 1, active, with columns in this
   order:
   - the core keys 1-7
   - every active Field, ordered by (order, key)
   - the core keys 8-13

   Every label is blank. Required columns are `result`, `tech_initials` and `date_serviced`. No
   column is read-only.
3. `allocate()`: `by` accepts `"level1"` in place of `"building"` (values are level 1 names).
   `"building"` stays accepted as a synonym and is stored as `"level1"`. For an unknown value,
   the error message contains "unknown level 1: " followed by the value.
4. `generate()`, the file names, the versioning and the refusals all stay as in Stage 2;
   `generate()` writes format 2.
5. `workbook_to_json()` also records, per sheet:
   - the AutoFilter range
   - every sheet protection flag
   - the error style of each data validation

   It also records the number format of the first data row. The anonymising rules stay as they
   are.

Every changed api function gets interface tests.

## 4. The workbook, format 2 (exact)

### 4.1 Sheets

The sheets, their order, their titles and their states are as in Stage 2. Workbook structure
stays locked.

### 4.2 Columns per subsystem sheet

Columns A and B are `asset_ref` and `row_checksum`. Both are hidden, and they always come
first. Then come the template's columns, in template order. A column is left off a sheet when
any of these is true:
- it is hidden in the template
- it is a level column whose name is blank on the site
- it is a level column and a level column above it is left off. A shown level column always
  has every level above it shown, because the dropdown formulas refer to them.
- it is a Field column whose Field is retired
- it is a Field column whose Field applies to no asset class under the sheet's subsystem, at
  any depth (spec 7: "A Field column appears on a subsystem sheet only if the Field applies to a
  class on that sheet")

Row 1 is hidden and holds the keys: `asset_ref`, `row_checksum`, then the column keys. Row 2
holds the labels: `Asset ref`, `Checksum`, then each column's label as defined in 2.1, with
` *` added when the column is required. Freeze panes at `C3`.

Asset class display name (spec 5a.1): a class's display name is its name. Where two or more
classes under the same subsystem share a name, each of them instead shows its group path below
the subsystem, then the name, joined with " / ". For example, "Panels / Power supply". Display
names are used in the asset_class cells, in `SARA_Classes_<i>` and on the Tasks sheet.

### 4.3 Rows

- Data rows start at row 3. The rows are the copy's assets on that sheet, sorted by level1,
  level2, level3, level4, asset class display name and asset ref, followed by exactly 50 blank
  rows.
- Pre-filled asset rows hold the following, and every other cell is empty (None, never ""):
  - `asset_ref` and `row_checksum`
  - each shown level column: the location's value
  - `subsystem`: the name
  - `asset_class`: the display name
  - `parent_barcode`: the value of the parent's barcode-role field, or empty when the asset has
    no parent
  - `rate_variant`
  - each shown Field column: the asset's stored value, written as below
- Field cells are written by type:

  | Field type | Cell content |
  |---|---|
  | text and list | the stored text |
  | number | a numeric cell of the stored value |
  | date | a date cell (Python `datetime.date`) |
  | yes/no | the text `Yes` or `No` |

- A Field that does not apply to the asset's own class leaves that cell empty.
- In blank rows, only `subsystem` is filled, with the sheet's subsystem name.

### 4.4 Row checksum (format 2)

`row_checksum` = the first 16 hex characters of SHA-256 over the UTF-8 text made by joining,
with `\x1f`:
- the asset ref
- then, for every column on that sheet from column C in sheet order, except the round-entry
  columns, the text `<key>=<value>`

`<value>` is the pre-filled cell written as text:
- dates as `YYYY-MM-DD`
- yes/no as `Yes` or `No`
- numbers as the stored normalised text
- empty cells as the empty string

The checksum therefore covers exactly the pre-filled columns the technician can see.

### 4.5 Protection and formats

Sheet protection is on with no password. The sheet allows AutoFilter. It forbids sorting,
inserting rows and deleting rows: in openpyxl, `autoFilter=False`, `sort=True`,
`insertRows=True` and `deleteRows=True` (spec 7.6).

`ws.auto_filter.ref` = `A2:<last column letter><last data row>`.

These cells are locked:
- rows 1-2
- columns A-B
- the `subsystem` column
- every cell below the last data row
- on asset rows only: every read-only column, and every Field cell whose Field does not apply to
  that asset's class

Every other cell in the data rows is unlocked, including read-only columns on blank rows, so a
new find can be entered in full.

The `date_serviced` cells and the date Field cells use number format `yyyy-mm-dd`.

### 4.6 Data validation

Each validation covers the column's data rows, from row 3 to the last data row. Each has
`allow_blank` true and the error alert on. The error style is `stop`, except for
`parent_barcode`, which uses `warning`: a barcode that isn't in the list warns but is allowed,
as spec 7.2 says.

`{L1}`, `{L2}` and `{L3}` are the column letters of level1-3 on that sheet.

| Column | Validation |
|---|---|
| level1 | `SARA_L1` |
| level2 | `OFFSET(INDEX(SARA_L2Val,MATCH({L1}3,SARA_L2Key,0)),0,0,COUNTIF(SARA_L2Key,{L1}3),1)` |
| level3 | `OFFSET(INDEX(SARA_L3Val,MATCH({L1}3&"\|"&{L2}3,SARA_L3Key,0)),0,0,COUNTIF(SARA_L3Key,{L1}3&"\|"&{L2}3),1)` |
| level4 | the same pattern with `SARA_L4Val`/`SARA_L4Key` and key `{L1}3&"\|"&{L2}3&"\|"&{L3}3` |
| asset_class | `SARA_Classes_<i>` |
| parent_barcode | `SARA_Containers` (style `warning`) |
| result | `SARA_Results` |
| defect_severity | `SARA_Severities` |
| tech_initials | `SARA_Technicians` |
| date_serviced | type `date`, operator `greaterThanOrEqual`, formula `DATE(2000,1,1)` |

In the level3 and level4 formulas, `\|` is a plain `|`; the backslash is only there so the
table renders. In every formula, the `|` sits between double quotes, as written.

Field columns by type:

| Field type | Validation |
|---|---|
| list with role manufacturer | `SARA_Manufacturers` |
| any other list | `SARA_VL_<value list key>` |
| yes/no | `SARA_YesNo` |
| date | type `date`, operator `greaterThanOrEqual`, formula `DATE(1900,1,1)` |
| number | type `decimal`, operator `between`, formula1 `-999999999999`, formula2 `999999999999` |
| text | no validation |

`rate_variant` and `defect_description` have no validation. Formulas are stored without a
leading `=`.

### 4.7 Lists sheet and defined names

Each name is an absolute range on `Lists`, one column each. An empty list refers to one empty
cell.

- `SARA_L1`: the distinct level1 values of the site's locations, sorted.
- `SARA_L2Key`/`SARA_L2Val`: the distinct (level1, level2) pairs with level2 not blank, sorted.
- `SARA_L3Key`/`SARA_L3Val`: the key is `level1|level2` and the value is level3, for the
  distinct triples with level3 not blank, sorted by (level1, level2, level3).
- `SARA_L4Key`/`SARA_L4Val`: the same pattern, keyed `level1|level2|level3`.
- `SARA_L<k>` names exist only for levels named on the site.
- `SARA_Classes_<i>`: the display names under the sheet's subsystem, sorted.
- `SARA_Containers`: the distinct, non-blank barcode-role values of the site's active assets
  whose class is a container, sorted.
- `SARA_Manufacturers`, `SARA_Technicians`, `SARA_Severities` and `SARA_Results`: as in
  Stage 2.
- `SARA_YesNo`: `Yes`, `No`.
- `SARA_VL_<key>`: one per Value List used by a list Field column shown on any sheet. It holds
  the list's items that are not retired, in item order (spec 7a.3).
- `SARA_Conditions` is gone, because Condition is now an ordinary list Field
  (`SARA_VL_condition`).

### 4.8 Tasks, Help and Meta

- Tasks: as in Stage 2, with the asset class column using display names, sorted by subsystem
  name, then display name.
- Help: as in Stage 2, plus lines containing exactly these two texts:
  - "Parent barcode: if the asset is inside a cabinet, rack or panel, pick or type that
    container's barcode."
  - "Use the filter buttons in row 2 to show one location and find a container's barcode."
- Meta: as in Stage 2. Same 11 keys, same order, same checksum; `sara_format` = `2`.

## 5. Screens

- Admin: the TemplateField inline's `key` is a select whose choices are `column_keys()`, plus
  any retired Field key already used in that template. `read_only` is editable.
- The allocate form's `copy-<i>-by` offers `all`, `subsystem`, `level1` and `assets`.
- Guide:
  - `sheet-designer.md` gains `## Columns from the field library` and `## Location levels`.
  - `round-generator.md` gains `## Parent barcode and filters`.
  - Each page is at least 300 words. `check_help` stays green.

## 6. Demo changes (`sara/demo/`)

`sara_demo --seed 1` additionally:
1. Marks Demo Alarm Panel, Demo Door Controller and Demo Recorder as containers. They already
   require barcodes.
2. Sets `level4_name` to "" on both demo sites, so the level 4 column is left out.
3. Creates Value List Group "Demo" and Value List `demo_cable_type` (name "Demo cable type",
   items `Cat6`, `Fibre`, `Coax` in that order).
4. Creates two Fields:
   - `demo_cable_type`: label "Cable type", type list, list `demo_cable_type`, applies to group
     CCTV, order 100.
   - `demo_battery_date`: label "Battery date", type date, applies to group Intruder Detection,
     order 101.
5. Sets values. Asset number `i` is the 0-based creation index used for descriptions:
   - every CCTV asset gets `demo_cable_type` = `["Cat6", "Fibre", "Coax"][i % 3]`
   - every Intruder Detection asset whose class is not a container gets `demo_battery_date` =
     `2025-<i % 12 + 1, two digits>-01`
6. After all assets exist, gives every non-container asset a parent. If the site has active
   container assets at exactly the same location, the parent is the one with the lowest
   barcode; if there are none, the asset keeps no parent. Every write goes through
   `full_clean()`.

`reset()` also removes the two demo Fields, the Value List and its group. Running it again still
changes nothing.

`sara_demo_round --seed 1` stays as in Stage 2. Allocation by building becomes `by: "level1"`.

## 7. Tests you must add

1. Workbook tests covering each rule in section 4:
   - a level left off on a site with a blank name
   - a Field column on only the sheets where it applies
   - a cell locked where its Field doesn't apply to the row's class
   - the parent barcode prefill and the warning style
   - the AutoFilter range and the protection flags
   - the checksum recomputed from the cells
   - the duplicate-name display path
2. A migration test for `rounds 0003`, forwards and backwards, on a template with relabelled and
   default-labelled columns.
3. An upgrade test from a 2b-1 database: a round copy generated before the upgrade can be
   generated again after it, giving format 2 and version 2.
4. A test that `RoundResult.values` survive the 2b-1 migrations. Oracle's 2b-1 report listed
   this test as missing.

## 8. Acceptance

1. `make check` is green, with every module at 85% coverage or more. The import-linter
   contracts are unchanged.
2. `sara_demo --seed 1` and `sara_demo_round --seed 1 --out <dir>` give two format 2 workbooks
   that follow section 4 exactly.
3. Caleb opens copy 1 in Microsoft 365 Excel and checks these. This is his manual check, not
   yours to claim:
   - no warnings appear
   - the filter buttons work on the protected sheet
   - the level dropdowns follow the level above
   - the parent barcode dropdown lists the cabinets and warns on an unknown value
   - Cable type shows only on the CCTV sheet
4. An upgraded database regenerates its round copies with nothing lost.

## 9. Report and record

- Commit on `stage-2b2-workbook`, with messages of the form `stage 2b-2: <item> - <what>`.
- Stage page `projects/sara/stage-2b2` (project-record): plan, decisions, deviations, questions.
- Final message:
  - the branch and its last commit
  - the `make check` summary (tests, per-module coverage)
  - the golden files that changed
  - the path of copy 1 written under `/Users/dad/sara/out/stage2b2-demo/`
  - anything not done and why
  - questions, with your options
