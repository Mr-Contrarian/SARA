# Stage 2b-1 brief: user-defined asset model (no workbook change)

Agreed by Caleb on 2026-12-25 (spec sections 5, 5a, 6, 7a, 11a.2, 13 stage 2b, 14). Read
`docs/spec-v1.md` sections 5, 5a, 6, 7a, 9.2, 11a, 11b and 14 first. Where this brief conflicts
with the spec, stop and report; do not pick one.

Goal: move SARA from the fixed model (Subsystem, building/level/area, fixed asset columns) to the
user-defined model of spec 5a, with **no change to any generated workbook**. The Stage 2 round
golden files `tests/golden/round_seed1_copy1.json` and `round_seed1_copy2.json` must stay
byte-identical; they prove the refactor. Workbook changes (named levels, field columns, parent
column, AutoFilter, `SARA_VL_` lists) are Stage 2b-2, not this stage.

## 1. Branch and rules

1. Work in `/Users/dad/sara`. Create branch `stage-2b1-model` from `stage-2-rounds`, then
   `git merge main` (main holds this brief and the spec; no rebase). Never commit to main, never
   push.
2. `make check` passes on every commit. Every module and core stays at 85% coverage or more.
3. Module boundaries (spec 11a.4-5) apply to production code and tests alike.
4. Data migrations must carry an existing Stage 2 database forward with no data lost (section 7).
   Reverse migrations are not required. Never change an existing migration's operations or
   dependencies; the only edit allowed to an existing migration is adding `run_before` (needed
   when a new core migration renames a model that a module's first migration points at).

## 2. Class tree (core)

1. Rename model `Subsystem` to `ClassGroup` with `migrations.RenameModel` (ids are kept). Add
   `parent` (FK self, null, `related_name="children"`, PROTECT) and `order` (int, default 0).
   Names are unique per parent: one conditional unique constraint for top-level groups (name
   where parent is null) and one for (parent, name).
2. `ClassGroup.clean()` refuses a parent that is the group itself or one of its descendants:
   message contains "would make a loop".
3. `ClassGroup` methods: `ancestors()` (list from the root down to the parent),
   `root` (property: the top-level ancestor, or itself), `descendant_ids()` (set of ids of every
   group below it, not itself), `path()` (names root first, joined " / ").
4. `AssetClass.subsystem` FK becomes `group` (FK ClassGroup, PROTECT, `related_name="asset_classes"`).
   Unique (group, name). Add `container` (bool, default False). Add a read-only property
   `AssetClass.subsystem` returning `self.group.root`, so existing readers keep working.
5. The shipped data migration keeps the five top-level groups (Intruder Detection, Access
   Control, CCTV, Intercom, Fire). In the UI and the guide a top-level group is called a
   subsystem.

## 3. Locations (core)

1. `Location` fields `building`, `level`, `area` are renamed `level1`, `level2`, `level3`
   (`RenameField`, data kept), and `level4` is added (blank default ""). Unique per
   (site, level1, level2, level3, level4). `clean()` refuses a gap (a filled level after a blank
   one): message contains "no gaps". `path()` returns the tuple of filled levels; `__str__`
   joins them with " / ".
2. `Site` gets `level1_name`, `level2_name`, `level3_name`, `level4_name` (text, blank allowed,
   defaults "Building", "Level", "Area", "Room") and `level_names()` returning the four as a
   list. A blank name means the level is unused on that site; `level1_name` may not be blank.

## 4. Value Lists and Fields (core)

1. `ValueListGroup`: name (unique), order. `ValueList`: group (FK, PROTECT), key (slug, unique),
   name, active (default True). `ValueListItem`: value_list (FK, `related_name="items"`), value,
   order, retired_at (datetime, null). Unique (value_list, value). `ValueListItem.delete()`
   raises `ValidationError` with a message containing "retire". `ValueList.current_items(at=None)`
   returns the item values, in order, that were not retired at `at` (now when None).
2. `Field`: key (slug, unique), label, type (`text`, `number`, `date`, `yesno`, `list`),
   value_list (FK ValueList, null), role (choices: blank, `description`, `manufacturer`, `model`,
   `serial`, `barcode`, `condition`, `notes`), applies_to_groups (M2M ClassGroup, blank),
   applies_to_classes (M2M AssetClass, blank), unique (bool), active (bool, default True), order
   (int), help_text (text). One active field per non-blank role (conditional unique constraint).
   `clean()`: type `list` needs a value list, or the role `manufacturer` (its items are the
   Manufacturer register); other types must not have a value list.
3. `Field.applies_to(asset_class)`: True when both M2Ms are empty, or the class is in
   applies_to_classes, or the class's group or any ancestor of it is in applies_to_groups.
4. Shipped data migration: Value List Group "General"; Value List key `condition`, name
   "Condition", items Good, Fair, Poor (in that order). Ready-made fields, in this order, applying
   to every class: `description` (text, role description), `manufacturer` (list, role
   manufacturer), `model` (text, role model), `serial` (text, role serial), `barcode` (text, role
   barcode, unique), `condition` (list, value list `condition`, role condition), `notes` (text,
   role notes). Labels: Description, Manufacturer, Model, Serial, Barcode, Condition, Notes.
5. New file `sara/core/fields.py`:
   - `fields_for_class(asset_class)`: active fields that apply, ordered by (order, key).
   - `field_for_role(role)`: the active field with that role, or None.
   - `clean_values(asset_class, values, *, client_id, asset_id=None, at=None) -> dict`: validates
     and returns normalised values. Raises one `ValidationError` listing every problem. A blank
     value (None or "" after strip) is dropped from the result. Rules and message fragments:
     - key not an active field: "unknown field <key>";
     - field does not apply to the class: "<key> does not apply to <class name>";
     - text: stored stripped;
     - number: `Decimal`, stored as text with trailing zeros removed and no exponent ("13.80" ->
       "13.8", "1E+1" -> "10"): "<label>: not a number";
     - date: a `date` or "YYYY-MM-DD", stored as "YYYY-MM-DD": "<label>: not a date (YYYY-MM-DD)";
     - yesno: True/False, or "yes"/"no"/"y"/"n"/"true"/"false" any case, stored as JSON true/false:
       "<label>: not yes or no";
     - list: the value must be a current item of the value list at `at` (`ValueList.current_items`),
       stored exactly as the item: "<label>: '<value>' is not in list <list name>";
     - role manufacturer: a Manufacturer name or alias, case-insensitive, stored as the canonical
       name: "<label>: '<value>' is not in list Manufacturers";
     - unique field: no other active asset of the same client (`site.contract.client`), other
       than `asset_id`, holds the same value: "<label> <value> is already used by <asset_ref>".
6. `Asset`: remove `description`, `manufacturer`, `model`, `serial`, `barcode`; add `values`
   (JSONField, default dict) and `parent` (FK self, null, SET_NULL, `related_name="children"`).
   `rate_variant`, `status`, `replaced_by`, `asset_ref`, `location`, `asset_class`, `site` stay.
   `Asset.value(role)` returns the value of the active field with that role ("" when unset).
   `Asset.clean()` keeps its location check and also:
   - runs `clean_values` on the keys of active fields in `values` (keys of retired fields are
     kept as they are and not checked) and stores the result;
   - a container class needs a barcode: message contains "container needs a barcode";
   - parent rules: parent must be active ("parent is not active"), of a container class
     ("parent is not a container"), on the same site ("parent is on another site"), and not the
     asset itself or one of its descendants ("would make a loop").
   `__str__`: asset ref and description value.
7. `RoundResult` (returns module): `condition` and `notes` move into a new `values` JSONField
   (keys `condition`, `notes`; blank values dropped). Data migration in returns.

## 5. Containers (core)

New file `sara/core/containers.py`:

1. `suggest_parents(asset) -> list[Asset]`: spec 5a.4. Candidates are active assets on the same
   site whose class is a container, excluding the asset and its descendants. Start with the
   asset's full filled path; a candidate matches when its location's filled path equals the path
   exactly. If none match, drop the last level and repeat, down to a one-level path. Return all
   matches at the first level that has any, sorted by (barcode value, asset_ref). Empty list
   when nothing matches.
2. `accept_suggestions(asset_ids) -> int`: for each listed asset with no parent and exactly one
   suggestion, set the parent (validated, audited); return how many were set.
3. `contents(container) -> list[Asset]`: every asset below the container at any depth, sorted by
   asset_ref.
4. `find_by_barcode(client_id, barcode) -> list[Asset]`: the client's asset whose barcode value
   matches (case-insensitive, stripped); if it is a container, followed by `contents()`. Empty
   list when no match.

## 6. Other modules follow the model

1. work_order_rules: `subsystem` becomes `class_group` (FK core.ClassGroup); `scope_buildings`
   becomes `scope_level1` (list of level-1 values) and `scope_level` becomes `scope_level2`
   (`RenameField`, data kept). Overlap (spec 6.3): same site and frequency, and one rule's
   group is the other's group or an ancestor of it, with intersecting scope and dates. The
   refusal message still starts "Overlaps" and names the clashing rules. `upsert_rule` takes
   `class_group_id`, `scope_level1`, `scope_level2`; `list_rules` returns those keys. Add
   `rules_matching(site_id, asset_class_id, frequency_id, level1, level2, on) -> list[int]`:
   ids of rules valid on date `on` whose group is the class's group or an ancestor and whose
   scope contains the location.
2. rounds: reads the new model; generated workbooks do not change at all. `building`, `level`,
   `area` columns are filled from level1-3; `subsystem` is the class's root group; asset
   attributes come from `values`; the condition dropdown comes from Value List `condition`
   (named range stays `SARA_Conditions`); asset classes listed on a sheet are every class under
   that root group. Allocation keeps `"by": "building"` meaning level 1 until Stage 2b-2.
3. demo: builds the same fictional data through the new model (same seed, same refs, same
   values). `tests/golden/demo_seed1.json` may be regenerated for the new shape (tell Caleb in
   your final message); the round golden files must not change.
4. class_library and pricing: follow the renames only.

## 7. Migrations from a Stage 2 database

An install that ran Stage 2 (`sara_demo --seed 1` and `sara_demo_round --seed 1`) and then
migrates to this branch keeps: every group id and name, every class with its group, every
location's levels, every asset's description, manufacturer name, model, serial and barcode as
`values` (blank ones dropped), every work order rule's group and scope, every RoundResult's
condition and notes, and the workbook copies. After migrating, `sara_demo_round --seed 1`
reports the round as already present and generating a copy again works.

## 8. Setup screens (Django admin)

1. ClassGroup: list shows `path()`, parent and order; filter by top level.
2. AssetClass: group, container flag; list filter by group.
3. Site: the four level names.
4. Location: level1-4 columns.
5. ValueListGroup; ValueList with an items inline (delete disabled; retire by setting
   retired_at).
6. Field: every attribute, M2Ms with filter_horizontal.
7. Asset change form: one form field per field that applies to the asset's class, named
   `value__<key>` (TextInput; a Select of current items for list fields; a checkbox for yesno),
   validated through `Asset.clean()`. A read-only "Suggested parents" line lists
   `suggest_parents()` as barcode and asset ref. Changelist search: an exact barcode match shows
   `find_by_barcode()` results (the container and its contents); other searches match asset ref
   and description. Changelist action "Accept suggested parent" runs `accept_suggestions()` on
   the selected assets and reports the count.
8. Menu (core registry): "Class tree", "Fields", "Value lists" entries replace "Subsystems".

## 9. Guide and help

New guide pages, each at least 200 words with a worked example: `docs/guide/class-tree.md`,
`docs/guide/fields-and-value-lists.md`, `docs/guide/containers.md` (include the perimeter
cabinet and the comms-room rack examples of spec 5a.4). Update pages that mention subsystems,
buildings or fixed asset columns. `manage.py check_help` passes.

## 10. Tests you must add (in addition to keeping all existing tests meaningful)

Tree loops refused; `root`/`ancestors`/`descendant_ids`; location gap refused; every rule of
`clean_values` (each message fragment); barcode unique per client but allowed across clients;
retired items refused after retirement and accepted with an earlier `at`; container needs a
barcode; every parent rule; the two `suggest_parents` examples from spec 5a.4 plus "no
suggestion" and "two suggestions"; `accept_suggestions` only fills single suggestions;
`find_by_barcode`; WO overlap across ancestor groups and no overlap across sibling groups;
`rules_matching`; the admin value form and barcode search; a migration test that builds a
Stage 2 schema with data (use `django.db.migrations.executor.MigrationExecutor` to migrate to
the Stage 2 leaf nodes, insert rows, migrate forward) and checks section 7.

## 11. Done means

`make check` green; round golden files byte-identical to `stage-2-rounds`; final message lists
branch, commits, test count, coverage per module, the decisions you made that this brief did
not cover, and anything you could not do.
