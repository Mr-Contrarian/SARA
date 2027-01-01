# Stage 4b-1 brief: shell list components and the Setup section out of the admin

Agreed by Caleb 2027-01-01 ("continue working through to 4d"; order 4b -> 4c -> 4d, then 4a6; 4b in two
parts: 4b-1 components + Setup, 4b-2 Contracts section + manufacturers + admin off the menu). Stage
page: `projects/sara/stage-4b-1`. Base: main (e914e87 plus briefs). Branch: `stage-4b-1-setup-screens`.
Spec: 11c (all of it, rule 9 is the core of this stage), 11a, 5, 5a, 7a, 13 stage 4b, the
2026-12-27 decisions (no admin stopgaps; Move to... explicit). Visual reference:
`docs/design/shell-mockup.html`. Boundaries: `.importlinter` (components live in core; each Setup
screen lives in the module that owns its records and reaches other modules only through api).

Loop link: a coordinator sets up the class tree, fields, value lists, frequencies, severity scales,
technicians, labour setup and the company details on shell screens without opening the Django admin.

## 1. Core components (sara/core, used by every module; build these first, one commit)

Build on `sara/core/screens.py` (ListScreen, RecordScreen, user columns). No third-party JS library
and nothing loaded from the internet; plain JS in core static, progressive: with scripts off every
action still works as a normal form post (add row, save cell form, move up/down buttons).

1. Flat list with add row (11c.9): a ListScreen may declare `editable` columns (a form field per
   column) and `can_add`. The grid then shows an add row at its foot; saving adds the record, keeps
   the row open and empty for the next one, and shows the new row in the list (ordered as the
   list is). Validation errors show on the offending cell.
2. Edit in place: click a cell of an editable column to edit; Tab next cell, Enter next row, Esc
   cancels; each cell saves on its own (one POST per cell, the model's full_clean runs); a refused
   value shows its message on the cell and keeps the old value; each save writes the usual audit
   entry. Permission: change perm of the model; without it cells are read-only.
3. Drag to reorder: a ListScreen with `order_field` shows a drag handle and move up / move down
   buttons; a drop POSTs the whole new sequence, saved in one transaction with one audit entry;
   order numbers are never shown. Within a parent only (tree or grouped list).
4. Side panel: a record too large for a row (declared `panel_form`) opens in a panel over the list
   (the list stays visible); Save closes it and refreshes the row; works without scripts as a
   normal page with the list under it.
5. Tree list: nodes with children (class groups and classes; later locations), expand/collapse,
   Add child opens an inline row under the selected node (parent set), stays open after save;
   drag among siblings only (rule 3); a `Move to...` action on a node opens a panel choosing the new
   parent and shows the impact first (counts and names: assets under it, sites, work order rules,
   client class codes, task lists that cover it under the old and the new parent), then Confirm.
   Moving never happens by drag. Cycles are refused.
6. Delete/retire: where the model already retires (retired_at) the row action is Retire/Restore;
   a hard delete is offered only where the model allows it and nothing refers to the record
   (the PROTECT rules stay; a refused delete shows why).
7. Help Mode keys for every new screen and component; `check_help` green.

## 2. Setup screens (each in its owning module; menu entries point at them, not the admin)

1. Class tree (class_library): one tree screen of class groups and asset classes (any depth), with
   each class's key fields editable in place (name, barcode required, container class, aliases as a
   side panel). Add child group / add class, drag among siblings, Move to... (section 1.5). Replaces
   the `Class tree` and `Asset classes` admin entries (one menu entry `Class tree`).
2. Fields (core or the module owning Field screens today): flat list, add row, edit in place (label,
   type, value list, subsystem restriction, required, active), drag order if Field has one.
3. Value lists (core): value list groups as a grouped list; a list opens its items as a flat list
   with add row, edit in place (value), drag order, Retire/Restore. Key shown read-only after
   creation.
4. Frequencies (class_library or core as owned): flat list, add row, edit in place, drag order.
5. Severity scales (core): list of scales; a scale opens its levels (name, rank, response text):
   add row, edit in place, drag order; the 5-level maximum message stays. A scale's contract link
   stays where it is set today (contract panel comes in 4b-2).
6. Technicians (core): flat list with add row and edit in place.
7. Labour classes, labour roles, work types (pricing): flat lists with add row and edit in place.
8. Task lists (class_library): a screen to find task lists by site, class and frequency; a list opens
   its tasks as a flat ordered list (add row, edit in place, drag order, delete task). Presets
   (site blank) shown as `Preset`.
9. Company details (core, NEW, Caleb 2027-01-01): one record per install (singleton):
   company name, ABN, address (multi-line), phone, email, logo (image, stored in media), quote
   number prefix (default `Q-`), quote validity in days (default 30). One Setup screen (record
   screen with a form). The shell header shows the company name (11c.1) when set. Used by 4c.

## 3. Tests and scenario

1. Component tests (core): add row (valid, invalid with cell message), edit in place (valid,
   refused value, no change perm), reorder (one transaction, one audit entry, order persisted),
   side panel form with and without scripts (plain POST), tree add child, drag refused across
   parents, Move to... impact counts and confirm, cycle refused.
2. A test module registering a ListScreen with editable columns and order gets add row, edit in
   place and reorder with no code of its own (11c.9 / stage 4b accept).
3. Each Setup screen: list, add, edit, reorder where ordered, permission checks.
4. Scenario step 16 (`test_16_setup_in_shell`): a coordinator (not superuser) builds a three-level
   class tree, a value list in a group with three items reordered, a list field restricted to one
   subsystem, a frequency, a four-level severity scale, a technician and the company details, all
   through shell URLs; no request goes to `/admin/`.
5. `make check` green, coverage floors held, `lint-imports` green, `check_help` green,
   `makemigrations --check` clean; the guide gains pages for the components (how to add, edit in
   place, reorder, Move to...) and each screen.
