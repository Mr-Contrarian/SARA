# Stage 3b-1 brief: model to workbook (field inventory, integrity rules, format 3, end-to-end scenario)

Agreed by Caleb 2026-12-26 ("1 & 2 yes": split 3b into 3b-1 and 3b-2; rounds may use
`work_order_rules.api`). Written by Wintermute from `docs/spec-v1.md`. Read first, in full: spec
sections 5, 5a, 6, 7, 7a, 11a, 11b, 13 and 13a, 14 (the 2026-12-26 entries),
`docs/design/data-model.md` sections 5 and 7 to 9, and the Stage 2b-2 brief (still applies where
this brief does not replace it). Where this brief and the spec disagree, stop that item and ask
Caleb.

Branch: `stage-3b1-model` from `main` (the commit that adds this brief). Never commit to `main`,
never push. Budget: about 5 hours. Report when `make check` is green or when blocked.

Loop link (spec 13a rule 4): this stage completes **model -> workbook -> technician**. It turns
green end-to-end steps 1 to 3 (section 8). Steps 4 to 8 stay "not built". It writes no import,
no Return Review and no billing: those are 3b-2 and 4.

## 1. Scope and placement

- Core changes in `sara/core/`; task lists in `sara/modules/class_library/`; rules in
  `sara/modules/work_order_rules/`; workbook in `sara/modules/rounds/`; results in
  `sara/modules/returns/`; quotes in `sara/modules/quotes/`; demo in `sara/demo/`; the scenario in
  `tests/e2e/`.
- One import-linter change, and only this one: contract `module-isolation-rules` no longer
  forbids `sara.modules.work_order_rules` for `sara.modules.rounds`; rename it "Rounds depends
  only on class_library and work_order_rules (api only)". Rounds still imports nothing from
  `work_order_rules` except `api`. Every other contract is unchanged.
- No new packages. PostgreSQL only: database checks may be `CheckConstraint`s or triggers
  created by `RunSQL` with a reverse.
- Golden files change (format 3, demo changes). Regenerate with `pytest --update-golden` and list
  every changed file in your report.
- Every migration below runs forwards and backwards on a database holding the 2b-2/3a demo data,
  and each has a test.

## 2. Integrity rules (spec 5, "Integrity rules")

### 2.1 No cascade into evidence (rule 1)

Change `on_delete` to `PROTECT` on exactly these foreign keys:
- core: `Contract.client`, `Site.contract`, `Location.site`, `Asset.site`, `Round.site`,
  `Defect.asset`, `Defect.location`, `Defect.round` (these three stay nullable)
- rounds: `WorkbookCopy.round`, `CopyAsset.asset`
- returns: `Return.copy`, `RoundResult.round`, `RoundResult.asset`, `RoundResult.source_return`
- work_order_rules: `WorkOrderRule.contract`, `WorkOrderRule.site`
- quotes: `Quote.contract`, `QuoteLine.defect` (stays nullable)

Add `Client.active` (boolean, default true). The admin delete action for clients and contracts is
replaced by "Make inactive" (client `active=False`; contract status `closed`). A refused delete
shows: "This record has service evidence or dependent records. Make it inactive instead."
Superusers can still delete records with nothing depending on them.

### 2.2 No disagreeing copies (rule 2)

Keep the columns; add database checks (triggers), each raising the message shown:
- `core_asset`: `site_id` equals its location's `site_id`. "The asset's site must be its
  location's site."
- `work_order_rules_workorderrule`: `contract_id` equals its site's `contract_id`. "The rule's
  contract must be its site's contract."
The existing `clean()` checks stay for friendly form errors.

### 2.3 Rule scope as location links (rule 3)

- Replace `WorkOrderRule.scope_level1` (JSON) and `scope_level2` (text) with
  `scope_locations`: many-to-many to `core.Location`, blank = whole site. Each linked location
  must be on the rule's site and be a **scope node**: a level-1 node (level2 to level4 blank) or a
  level-2 node (level3 and level4 blank). The 2b rule "level 2 only under exactly one level 1"
  becomes: a rule's links are all level-1 nodes, or exactly one level-2 node.
- Core gains `sara/core/locations.py` with:
  - `scope_node(site_id, level1, level2="") -> Location`: get or create the node row.
  - `rename_level(site_id, level, old, new) -> int`: in one transaction, renames that level's
    value on every location row of the site whose path above it matches, scope nodes included;
    returns rows changed; refuses a rename that would collide with an existing row.
  - `covers(node, location) -> bool`: true when the location is inside the node.
- `work_order_rules.api`: `upsert_rule(..., scope_location_ids: list[int] | None = None, ...)`
  replaces the two scope arguments; `list_rules` returns `scope_location_ids` (sorted);
  `rules_matching(site_id, asset_class_id, frequency_id, location_id, on)` replaces the level
  arguments. New: `covered_pairs(site_id, items: list[tuple[int, int]], frequency_ids, on) ->
  set[tuple[int, int]]`, where items are (asset_class_id, location_id); it returns the
  (asset_class_id, frequency_id) pairs for which at least one item has at least one matching rule.
- Overlap (spec 6.3) compares scopes through `covers`.
- Migration: each existing rule's text scope becomes links to scope nodes (created as needed);
  backwards restores the text. Rename test: renaming a building with `rename_level` keeps every
  rule matching the same assets.

### 2.4 Defect and quote consistency (rule 4)

Triggers:
- `core_defect`: when both are set, the asset's location site equals `location`'s site; when the
  round is set, its site equals the site of the asset (or of the location when no asset).
  "A defect's asset, location and round must be on one site."
- `quotes_quoteline`: when `defect` is set, the defect's site belongs to the quote's contract.
  "A quoted defect must belong to the quote's contract."
`Defect.clean()` gains the same check.

### 2.5 Alias tables (rule 5)

- New core models `AssetClassAlias(asset_class, alias)` and `ManufacturerAlias(manufacturer,
  alias)`. Each alias is unique within its table, case-insensitively and trimmed (a unique
  constraint on `Lower(alias)`). An alias may not equal any class name (or manufacturer name)
  case-insensitively: "'<alias>' is already a name or alias of <other>."
- Admin: aliases are inlines on the class and manufacturer screens.
- Migration: copies the JSON lists into the tables, then drops the JSON columns. A clash stops the
  migration with the message naming both owners. Backwards rebuilds the lists.
- `sara/core/fields.py` and anything else reading `aliases` use the tables.

## 3. Field inventory changes

### 3.1 Field audience (spec 5a.3)

- `Field.audience`: `customer` | `internal`, required, **no model default**. The admin add form
  shows no pre-selected choice; saving without one gives "Choose who sees this field: customer or
  internal." The migration sets every existing field to `customer`.
- `sara/core/fields.py` gains `customer_field_keys() -> list[str]` (active fields with audience
  customer, in order). Nothing else uses it yet; reports (Stage 4) will.

### 3.2 New ready-made fields

Data migration (get_or_create, so re-running is safe), group "General":
- `date_installed`: label "Date installed", type date, audience customer, order after condition.
- `client_asset_id`: label "Client asset ID", type text, role `client_asset_id` (new Role),
  audience customer, order after date_installed.
Existing templates gain both as TemplateField rows at the end of their field columns;
`client_asset_id` is `read_only=True` there and in `default_template`.

### 3.3 Client classification codes

New core model `ClientClassCode(client, class_group nullable, asset_class nullable, code)`:
exactly one of class_group and asset_class (check constraint); unique (client, class_group) and
unique (client, asset_class) as conditional constraints. Admin under Contracts. Not on the
workbook in this stage.

### 3.4 Task lists per site

- `TaskList` gains `site` (FK core.Site, null = preset, PROTECT) and `source_preset` (FK self,
  null, SET_NULL). Constraints: unique (asset_class, frequency) where site is null; unique (site,
  asset_class, frequency) where site is set. The old unique constraint goes.
- `class_library.api`:
  - `set_task_list(asset_class_id, frequency_id, tasks, site_id=None) -> int`
  - `get_task_list(asset_class_id, frequency_id, site_id=None) -> list[str] | None`: the site's
    list; when the site has none, the preset; None when neither exists.
  - `copy_presets_to_site(site_id) -> int`: copies every preset the site lacks, setting
    `source_preset`; returns how many were created; existing site lists are never overwritten.
  - `list_task_lists(asset_class_ids, site_id=None)`: one dict per (class, frequency) with
    `asset_class_id`, `frequency_id`, `tasks`, `source` ("site" or "preset"), site lists winning.
- Migration: every existing list becomes a preset; then each existing site gets copies.
- Admin under Setup lists presets and site lists with a Site filter.

### 3.5 Results, defects, contracts

- `RoundResult` (returns): remove `work_order_rule` and `frequency`; add `frequencies` (M2M
  core.Frequency, the frequencies serviced), `technicians` (M2M core.Technician, resolved from the
  initials), `tech_notes` (text, blank). `tech_initials` becomes max_length 40. Migration moves a
  stored `frequency` into `frequencies`; backwards takes the highest-months one.
- `Defect` gains `material_required`, `labour_required`, `plant_required` (text, blank).
- `Contract.multi_frequency_rule` default becomes `each`. Existing contracts keep their stored
  value. `sara_demo` creates its contract with the default.

## 4. Workbook, format 3

Everything in the 2b-2 brief section 4 stays unless changed here. Meta `sara_format` = `3`.

### 4.1 New core columns

`CORE_COLUMNS` gains, after `date_serviced` in this order:

| key | default label |
|---|---|
| `tech_notes` | Tech notes (internal) |
| `defect_material` | Material required |
| `defect_labour` | Labour required |
| `defect_plant` | Plant / equipment required |

All four are round-entry keys (excluded from the checksum) and never read-only. Free text, no
data validation; width 40 for `tech_notes`, otherwise the usual rule. A migration adds them to
every existing template in that order, after its last core column, not hidden.

### 4.2 Technician initials

`tech_initials` keeps the `SARA_Technicians` dropdown but with style `warning` (several initials
joined with "/" are allowed). Help gains a line containing exactly: "Two technicians on one
asset: type both sets of initials joined with /, for example AB/CD."

### 4.3 Tasks sheet

- Columns: `Subsystem`, `Asset class`, `Frequency`, `Step`, `Task` (widths 24, 30, 12, 8, 80).
- `ws.auto_filter.ref` = `A1:E<last row>`; protection as the data sheets (filter allowed).
- Rows: for the copy's assets, the (asset class, frequency) pairs returned by
  `work_order_rules.api.covered_pairs` with the round's site, frequencies due and
  `on` = round `planned_start` (today when blank). Under `supersede`, keep per class only the
  highest-months frequency among its covered pairs. Under `each`, every covered pair.
- Tasks come from `list_task_lists(..., site_id=round.site_id)`. A pair with no list gets one row
  with Step empty and Task = `NO_TASK_LIST`.
- Sorted by subsystem name, class display name, frequency months, step.
- A class with no covered pair has no rows. The Help sheet gains a line containing exactly:
  "The Tasks sheet lists only the work your work orders cover. Use its filter buttons to show
  one subsystem or class."

## 5. Screens and guide

- Admin as in sections 2 and 3. The defect admin shows the three estimate fields under a heading
  "Technician's estimate (internal)".
- Guide: `sheet-designer.md` gains `## Internal columns`; a new or existing page gains
  `## Field audience` and `## Task lists per site`; each page stays at least 300 words;
  `check_help` stays green.

## 6. Demo changes (`sara/demo/`)

`sara_demo --seed 1` additionally:
1. Creates presets from `TASKS` (as today), then calls `copy_presets_to_site` for both sites,
   then on `DEMO-S1` only replaces the Demo Fixed Camera 12M list with the preset's steps plus
   "Check the camera view against the site record" as the last step.
2. Writes aliases into the alias tables (same values as today).
3. Creates rules with `scope_location_ids` (scope nodes "Block A" and "Block B").
4. Leaves `multi_frequency_rule` at the default (`each`).
5. Sets `client_asset_id` = `CA-<asset ref>` on every asset of `DEMO-S1`, and `date_installed` =
   `2024-<i % 12 + 1, two digits>-15` on every non-container asset.
6. Creates ClientClassCode rows: each subsystem gets `SS-<first three letters, upper>`; each
   class gets `AC-<first four letters of the name after "Demo ", upper>`.
`reset()` removes everything it created; running it twice still changes nothing.

## 7. Tests you must add

1. Each trigger and constraint in section 2, through the ORM and through raw SQL (the database
   refuses, not only `clean()`).
2. Each PROTECT in 2.1: deleting the parent of an existing result, defect or copy is refused.
3. `rename_level` keeps rule matching; a colliding rename is refused.
4. Alias uniqueness (case and spaces), alias-equals-name refusal, and the alias migration on clash
   and no clash.
5. Field audience required on the admin form; existing fields migrated to customer.
6. Task list fallback order (site, preset, none) and `copy_presets_to_site` never overwriting.
7. Tasks sheet: covered pairs only; supersede vs each; the site list (not the preset) on
   `DEMO-S1` for Demo Fixed Camera 12M; the filter range.
8. Format 3 columns, checksum unchanged by the four new entry columns, warning style on initials.
9. Every migration forwards and backwards on demo data.

## 8. The end-to-end scenario (spec 13a rule 2)

`tests/e2e/test_round_trip.py`, run by `make check`, one fresh database per run, fictional data
only. Steps are separate test functions in order, sharing state through a module-scoped fixture.

1. `test_1_setup`: `sara_demo --seed 1`; asserts two sites, task lists copied to both, rules with
   scope links.
2. `test_2_round`: plans a round on `DEMO-S1` with 6M and 12M due, allocates one copy, generates
   it; asserts format 3, the Tasks sheet rows for 6M and 12M, and the four new columns.
3. `test_3_technician`: `tests/e2e/technician.py` provides `fill(xlsx_bytes, actions) -> bytes`,
   which edits the workbook only in cells a technician can edit, as Excel would (openpyxl,
   keeping protection and validations). The scenario's actions, on named demo assets:
   - three assets Pass, initials of one technician, today's date
   - one Fail with defect description, a severity, material "1 x detector", labour "1 hour",
     plant "Ladder", and tech notes "Needs a longer bracket"
   - one Pass with initials "AB/CD" (two demo technicians)
   - one asset's serial corrected
   - one asset Removed
   - one new asset in the first blank row of its sheet (location, class, description, result
     New asset)
   - one asset Not tested - no access
   - every other asset left blank (unreported)
   It asserts the saved file reopens, untouched rows keep valid checksums, edited cells hold the
   new values, and protection is still on.
4. `test_4_import` (stage 3b-2), 5. `test_5_review` (3b-2), 6. `test_6_approve` (3b-2),
   7. `test_7_billing` (4), 8. `test_8_reports` (4): each body is a docstring saying exactly what
   it will assert (from spec 9 and 10 and data-model.md section 9), then
   `pytest.xfail("not built: stage <x>")`.

A later stage replaces an xfail with real assertions and must not change steps 1 to 3 except to
add checks.

## 9. Acceptance

1. `make check` green; every module at 85% coverage or more; import-linter changed only as in
   section 1.
2. The scenario reports steps 1 to 3 passed and 4 to 8 xfailed.
3. `sara_demo --seed 1` and `sara_demo_round --seed 1 --out <dir>` give format 3 workbooks that
   follow section 4.
4. Caleb opens copy 1 in Microsoft 365 Excel (his check, not yours to claim): no warnings; the
   Tasks filter works; "AB/CD" is accepted with a warning; the four new columns take text.
5. A database holding 3a demo data migrates forward with nothing lost, and back.

## 9a. Clarifications (added before the build started)

1. `rename_level(site_id, level, old, new)`: `old` is the path from level 1 down to `level`
   (a tuple of texts); for level 1 a plain string is also accepted. Save rows one at a time so
   each change is audited.
2. Nothing cascades any more, so `sara_demo`'s `reset()` must delete child-first. Add small
   api functions where it needs them (for example deleting a site's rounds, rules or task lists);
   demo still imports only core and `api`/`events`.
3. `client_asset_id = CA-<asset ref>` puts asset refs inside text. The golden normaliser must
   turn a known asset ref inside any text into its token, as it does for whole refs.
4. Tests that import several modules (integrity, migrations) go in `tests/`, not under
   `sara/core/tests` (core may import no module).
5. Transactional tests that flush the database also remove migrated data (ready-made fields,
   presets). The e2e fixture and migration tests rebuild the database (drop all tables, migrate)
   before and after.
6. Section 5's 300-word rule applies to the guide pages this stage edits or adds.
7. ClientClassCode rows are configuration, not evidence: they go with their client
   (CASCADE is allowed there).
8. Extra database refusals beyond section 2 are allowed (for example a location changing site
   while assets are on it) as long as every message in section 2 is exact.

## 10. Report and record

- Commit on `stage-3b1-model`, messages `stage 3b-1: <item> - <what>`.
- Stage page `projects/sara/stage-3b1` (project-record): plan, decisions, deviations, questions.
- Final message: branch and last commit; `make check` summary (tests, per-module coverage);
  scenario result per step; changed golden files; path of copy 1 under
  `/Users/dad/sara/out/stage3b1-demo/`; anything not done and why; questions with your options.
