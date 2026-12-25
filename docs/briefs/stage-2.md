# Stage 2 brief: Sheet Designer and Round Generator

Agreed by Caleb 2026-12-25 ("go"; target Excel is Microsoft 365 on ordinary laptops; never
assume macros or VBA are available). Written by Wintermute from `docs/spec-v1.md`. Read first,
in full: spec sections 5, 6.4, 7, 9.1, 11a, 11b.3, 12, 13 stage 2, and this brief. Stage 1 and 1b
briefs still apply (layout, boundaries, audit, Help Mode, `make check`). Where this brief and the
spec disagree, stop that item and ask Caleb.

Branch: `stage-2-rounds` from `main` (3417cac or later). Never commit to `main`, never push.
Budget: about 4 hours. Report when `make check` is green or when blocked.

This brief pins the workbook format exactly: Stage 3 (Return Review) reads these files back, and
the grader opens them cell by cell. Names, positions and formulas below are exact.

## 1. Scope and placement

All new code is in `sara/modules/rounds/` (Sheet Designer and Round Generator, spec 11a.3),
plus the demo command in `sara/demo/`. rounds may use core and `class_library.api` only
(11a.5). No new packages; openpyxl 3.1.5 is already pinned. No macros, no VBA, no `.xlsm`, no
external links, no formulas in data cells (data validation formulas only).

## 2. Model changes (rounds)

- `WorkbookCopy` gains `file` (FileField, `upload_to="workbooks/"`, blank), `checksum`
  (CharField 64, blank) and `generated_at` (DateTimeField, null). `version` keeps default 1.
- Settings: `MEDIA_ROOT` = env `SARA_MEDIA_ROOT`, default `BASE_DIR / "media"` (git-ignored).
- Template rules (`TemplateField.clean()` / `SheetTemplate`): the keys `building`, `subsystem`,
  `asset_class` and `result` can never be hidden; refusal message contains "cannot be hidden".
  A catalogue key with no TemplateField row in a template counts as hidden.

## 3. API (`sara/modules/rounds/api.py`), exact signatures

1. `default_template(contract_id: int) -> int`: returns the contract's active SheetTemplate id;
   when none exists, creates "Default" version 1, active, with all 18 catalogue keys in
   catalogue order (spec 7), labels = the `TemplateField.Key` labels, required = `result`,
   `tech_initials`, `date_serviced`.
2. `plan_round(site_id: int, period_label: str, frequency_codes: list[str], planned_start=None,
   planned_end=None) -> int`: creates a planned Round.
3. `allocate(round_id: int, copies: list[dict]) -> list[int]`: each dict is
   `{"technicians": [initials...], "by": "all"|"subsystem"|"building"|"assets", "values": [...]}`
   (`values`: subsystem names, building names or asset refs; ignored for "all"). Scope = the
   site's active assets. Replaces any existing copies of the round (copy numbers 1..n in list
   order), stores `allocation = {"by": ..., "values": [...]}` and the CopyAsset rows. Raises
   `ValidationError` when: an asset would be in no copy (message contains "not in any copy: "
   followed by the refs, comma-separated); in two copies ("in more than one copy: " + refs); an
   unknown technician, subsystem, building or ref ("unknown " + what); the round is not
   `planned` ("already issued").
4. `generate(copy_id: int) -> bytes`: builds the workbook (section 4), saves it to `file`
   (name below), sets `checksum`, `generated_at`, status `issued`; the round becomes `issued`.
   First generation keeps version 1; each later generation adds 1 (a re-generated workbook
   supersedes older versions, spec 7.7). Refuses copies with status `imported` or `void`
   ("Copy is imported" / "Copy is void"); refuses a contract without a severity scale
   ("no severity scale"); uses `default_template()` when the contract has no active template.
5. `workbook_to_json(data: bytes) -> dict`: the normaliser of spec 11b.3 (section 6).
6. File name: `<site code>_<period label>_copy<n>_v<version>.xlsx`, spaces and `/` replaced by
   `-`.

Every api function gets interface tests (11b.2).

## 4. The workbook (exact)

Sheets, in this order:
1. One sheet per subsystem that has at least one asset in the copy, plus (for `by: subsystem`)
   every allocated subsystem even if it has no assets, sorted by subsystem name. Title = the
   subsystem name with any of `[]:*?/\` replaced by `-`, cut to 31 characters.
2. `Tasks`, 3. `Help`, 4. `Lists` (state `veryHidden`), 5. `Meta` (state `veryHidden`).

Subsystem sheets:
- Columns: A = `asset_ref`, B = `row_checksum` (both hidden), then the template's visible fields
  in template order.
- Row 1 (hidden) holds the column keys (`asset_ref`, `row_checksum`, then field keys). Row 2
  holds the labels: `Asset ref`, `Checksum`, then each field's label, with ` *` appended when
  the field is required. Freeze panes at `C3`.
- Data rows start at row 3: the copy's assets of that subsystem, sorted by building, level,
  area, asset class name, asset ref; then exactly 50 blank rows for new finds.
- Pre-filled asset rows: `asset_ref`; `row_checksum`; building, level, area (from the
  location), subsystem (name), asset_class (name), description, manufacturer (name), model,
  serial, barcode, rate_variant. All other fields empty. Blank rows: only `subsystem` filled
  (the sheet's subsystem). Empty values are empty cells (None), never `""`.
- `row_checksum` = first 16 hex characters of SHA-256 over the UTF-8 text made by joining, with
  the separator `\x1f`, the asset ref then the 11 attributes in this order: building, level,
  area, subsystem, asset_class, description, manufacturer, model, serial, barcode,
  rate_variant (blank = empty string). It always covers all 11, whatever the template hides.
- Protection: sheet protection on, no password. Locked: rows 1-2, columns A-B, the subsystem
  column, and every cell below the last data row. Unlocked: every other field cell in the data
  rows (asset rows and blank rows). `date_serviced` cells use number format `yyyy-mm-dd`.
- Data validation (type `list` unless stated, `allow_blank` true, error alert on, style
  `stop`), applied to the field's data-row range (row 3 to the last data row), only for fields
  shown on the sheet. `{B}` = the building column letter, `{r}` = 3 (first data row):
  - building: `SARA_Buildings`
  - level: `OFFSET(INDEX(SARA_LevelVal,MATCH({B}{r},SARA_LevelKey,0)),0,0,COUNTIF(SARA_LevelKey,{B}{r}),1)`
  - area: the same with `SARA_AreaVal` and `SARA_AreaKey`
  - asset_class: `SARA_Classes_<i>`, i = the sheet's 1-based position among subsystem sheets
  - manufacturer: `SARA_Manufacturers`; result: `SARA_Results`; condition: `SARA_Conditions`;
    defect_severity: `SARA_Severities`; tech_initials: `SARA_Technicians`
  - date_serviced: type `date`, operator `greaterThanOrEqual`, formula `DATE(2000,1,1)`
  (Formulas are stored without a leading `=`, as openpyxl writes them.)

Lists sheet and workbook-scoped defined names (absolute ranges on `Lists`, one column each):
- `SARA_Buildings`: distinct buildings of the site's locations, sorted.
- `SARA_LevelKey` / `SARA_LevelVal`: distinct (building, level) pairs with a non-blank level,
  sorted by building then level, in two parallel columns (key = building).
- `SARA_AreaKey` / `SARA_AreaVal`: the same for (building, area).
- `SARA_Classes_<i>`: asset classes of that sheet's subsystem, sorted by name.
- `SARA_Manufacturers` (all, by name), `SARA_Technicians` (all initials, sorted),
  `SARA_Severities` (the contract scale's level names by order).
- `SARA_Results`: `Pass`, `Fail - defect raised`, `Not tested - no access`,
  `Not tested - other`, `Removed`, `New asset` (spec 7.3, this order).
- `SARA_Conditions`: `Good`, `Fair`, `Poor` (Wintermute's choice; Caleb may change it).
- An empty list refers to one empty cell.

Tasks sheet: row 1 headers `Asset class`, `Frequency`, `Step`, `Task`; then, for every asset
class present in the copy (sorted by subsystem name, then class name) and every applied
frequency, one row per task (`Step` 1..n). Applied frequencies follow the contract's
multi-frequency rule (spec 6.4): `supersede` = only the round's highest-months frequency;
`each` = every round frequency, ascending months. No task list: one row with Step empty and Task
`No task list set up - ask the coordinator`. Sheet protected (no unlocked cells).

Help sheet: A1 `How to fill in this workbook`; below, in column A, a one-page technician guide:
every result value and when to use it, how to add a new asset in the blank rows, how to raise a
defect (result, defect description, defect severity), that `Removed` is the only way to remove
an asset, and "Do not delete rows or sheets" (a deleted row counts as not reported, spec 9.5).
Sheet protected.

Meta sheet: column A keys, column B values, rows 1-11 in this order: `sara_format` (`1`),
`round_id`, `site_code`, `period_label`, `copy_number`, `workbook_version`, `template_version`,
`technicians` (initials, comma-joined, sorted), `frequencies` (codes by ascending months,
comma-joined), `generated_at` (ISO 8601 UTC), `checksum`.
`checksum` = SHA-256 hex of the canonical JSON (`sort_keys=True`, separators `(",", ":")`) of
`{"round_id", "copy_number", "workbook_version", "template_version", "sheets": {<sheet title>:
[[asset_ref, row_checksum], ...]}}` (asset rows only, sheet order). Stored on the copy too.

Workbook protection: `lockStructure` on (sheets can't be added, renamed or unhidden).

## 5. Screens and commands

- `GET /rounds/<round_id>/` (login): round status, frequencies, each copy (number,
  technicians, asset count, version, status, download link when generated), a Generate button,
  an Allocate link, and `{% help_icon "round-generator.copies" %}`.
- `GET|POST /rounds/<round_id>/allocate/` (login): form with `copies` (count) and, for i = 1..n,
  `copy-<i>-technicians` (comma-separated initials), `copy-<i>-by`, `copy-<i>-values`
  (comma-separated). Valid POST calls `allocate()` and redirects to the round page; errors
  re-show the form with the message.
- `POST /rounds/<round_id>/generate/` (login): `generate()` for every live copy, redirect.
- `GET /rounds/copy/<copy_id>/download/` (login): the stored file, content type
  `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, attachment with the
  file name of 3.6; 404 when never generated.
- `GET /rounds/` (login): every round (site, period, status) linking to its round page. URLs
  live in `sara/modules/rounds/urls.py` (namespace `rounds`), included from `sara/urls.py`;
  core does not reference them. The module's registry menu gains `("Rounds",
  "rounds:round_list")`. Rounds themselves are still created in the core Round admin (or by
  `plan_round`).
- `python manage.py generate_round --round <id> [--out DIR]`: generates every copy, writes the
  files to DIR when given, prints the paths.
- Guide: `round-generator.md` and `sheet-designer.md` get real text (>= 200 words each) with a
  `## Copies` heading on round-generator; `check_help` stays green.

## 6. Demo round and golden files

- `python manage.py sara_demo_round --seed 1 [--out DIR]` (in `sara/demo/`, rounds api only):
  needs `sara_demo --seed 1` first. At demo site `DEMO-S1` plans round `2027-H1`, frequencies `6M`
  and `12M`, planned 2027-03-01 to 2027-03-31, allocates two copies by building: copy 1
  `Block A` (DT1), copy 2 `Block B` (DT2); generates both; with `--out`, writes them. Running it
  again changes nothing.
- `workbook_to_json()` output contains at least, per sheet in order: title, state, cell values
  of every non-empty cell, hidden rows and columns, column widths, freeze panes, sheet
  protection flags, unlocked cell ranges, data validations (range, type, operator, formulas,
  allow_blank); plus defined names with their ranges, workbook protection, and the Meta values
  without `generated_at` and `checksum`. Stable across runs and databases: every asset ref is
  replaced by `@1`, `@2`, ... in order of first appearance, every row checksum by `#`, and
  `round_id` by `@round`.
- Golden files `tests/golden/round_seed1_copy1.json` and `round_seed1_copy2.json`, compared by a
  test; `pytest --update-golden` rewrites them (the Stage 1 mechanism). Report any golden
  change.
- The Stage 1 golden file must not change.

## 7. Acceptance (spec 13 stage 2)

1. `make check` green (11b, all stages so far), import-linter contracts unchanged in spirit:
   rounds imports nothing from pricing, quotes, reports, returns or work_order_rules.
2. `sara_demo_round --seed 1 --out <dir>` gives two `.xlsx` files that follow section 4 exactly.
3. Caleb opens copy 1 in Microsoft 365 Excel: no macro or repair warning; dropdowns work,
   including level and area following the building; locked cells refuse edits; sheets cannot
   be added, renamed or unhidden. (Manual check by Caleb; not yours to claim.)
4. Allocation refuses gaps and overlaps with the briefed messages.
5. Guide pages drafted (Caleb reviews them).

## 8. Report and record

- Commits on `stage-2-rounds`, `stage 2: <item> - <what>`.
- Stage page `projects/sara/stage-2` (project-record): plan, decisions, deviations, questions.
- Final message: branch and last commit; `make check` summary (tests, per-module coverage); the
  path of one generated demo workbook for Caleb to open (write it under
  `/Users/dad/sara/out/`, which is git-ignored); anything not done and why; questions with
  your options.
