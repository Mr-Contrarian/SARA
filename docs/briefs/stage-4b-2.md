# Stage 4b-2 brief: Contracts section, manufacturers, users and audit on the shell; admin off the menu

Agreed by Caleb 2027-01-01 ("continue working through to 4d"; 4b in two parts). Stage page:
`projects/sara/stage-4b-2`. Base: branch `stage-4b-1-setup-screens` (not yet merged; it merges first).
Branch: `stage-4b-2-contract-screens`. Spec: 11c (rule 9), 5, 5a, 7, 7a, 8a, 8b, 13 stage 4b (accept,
Manufacturers paragraph), section 2 roles. Use the 4b-1 components (managed list, tree list, side
panel, Move to...) for every screen; no new list machinery. Boundaries: `.importlinter`; each screen
lives in the module that owns its records. Roles: Contracts screens are Coordinator and Admin
(section 2); Users and Audit log are Admin only.

Loop link: after this stage a coordinator and an admin run SARA without ever opening `/admin/`.

## 1. Contracts section (core unless stated)

1. Clients: flat list, side panel (code, name, notes), add beside the list.
2. Client class codes: flat list grouped by subsystem (`Subsystem / Class`, sorted subsystem then
   class, as the 4a5-1f admin), filter by client and text; edit in place of Code and the flags
   (barcode, group, make, model, serial required); add row (client, group or class, code). The
   group-or-class and unique rules show on the cell.
3. Contracts: flat list, side panel: client, number, name, status, GST mode, require client
   reference to issue, defect category list, and the contract's severity scale (shown; `Copy a
   preset scale` and `Edit levels` link to the 4b-1 severity screen).
4. Sites: flat list, side panel: client, code, name, level names (four), site asset ref prefix;
   the next ref counter is shown read-only.
5. Locations: a tree per site (site picker), four levels, the 4b-1 tree list: add child, edit name,
   sibling order, `Move to...` with impact (assets, child locations, work order rules with a
   location scope) before confirm. Retire where the model retires.
6. Assets: list screen (the asset register's filters: site, levels, group, class, make, model,
   barcode, status, text) with an Add asset side panel; an asset record screen (11c.7 record
   pattern): Details panel (class, location, parent container, status, every active field for its
   class, editable by Coordinators), History panel (round results newest first: round, date,
   result, technician, notes), Defects panel (its defects with severity, category, status),
   Audit panel. `Move to...` a new location with impact; Retire/Replace through the existing
   status rules (never a hard delete). Asset refs are never edited.
7. Work order rules (work_order_rules): flat list filtered by client, contract and site; add row and
   edit in place of every rule field; the rule's clash and date rules show on the cell.
8. Rate lines and contract labour rates (pricing): flat lists filtered by contract; add row and
   edit in place (class, frequency, unit price, SOR code and description for rate lines; the
   8b fields for labour rates).
9. Sheet templates (rounds): flat list, a template opens its columns as an ordered list: drag to
   reorder (4b-1 reorder), edit in place of the column settings, add and remove columns; the
   generated workbook follows the new order (test with the round generator).
10. Workbook copies and round results leave the menu; they are reached from the round and return
    screens as today.

## 2. Manufacturers (core; spec 13 stage 4b Manufacturers paragraph)

1. List: make, aliases, asset count, Needs review badge; filters Needs review and text; add row;
   Mark reviewed (row action and bulk).
2. Merge into another make: side panel choosing the target, showing the asset count that moves;
   `Remember this spelling` ticked by default (the merged name becomes an alias of the target);
   unticked only moves the assets; the merged make is deleted; one audit entry.
3. Rename: fixes the spelling; the old spelling is kept as an alias; audited.
4. Workbook: the Manufacturer column offers the register as a dropdown with the validation as a
   warning (any typed make accepted); import adds an unknown make as needs review (check the
   current behaviour; add only what is missing).

## 3. Admin section

1. Users (Admin only): list (username, name, email, role, active, last login); side panel to add a
   user (username, name, email, role group, active) and edit; `Set password` form (Django's
   password validators; the password is never shown or logged); deactivate instead of delete.
2. Audit log (Admin only): read-only list, newest first, filters user, record type, date range and
   text; an entry opens its changes.
3. The menu keeps one admin link: `System administration` (superusers only). No other menu entry
   points at `/admin/`.

## 4. Tests and scenario

1. Every screen: list, add, edit in place or panel, permission checks per role, the refused-value
   messages.
2. Menu test: for each role, every menu entry except System administration resolves to a non-admin
   URL (this is the stage 4b accept).
3. Manufacturers: merge with and without remember, rename keeps alias, needs review filter, the
   workbook warning validation, import of an unknown make.
4. Locations and assets Move to...: impact counts, confirm, cycle refused.
5. Sheet template reorder changes the generated workbook's column order.
6. Scenario step 17 (`test_17_contracts_in_shell`): an Admin and a Coordinator (non-superusers) set
   up the Stage 1 acceptance (a fictional client with 2 sites, 3 subsystems, classes, task lists,
   rates and work order rules) and the Stage 2b site level names, a location tree and an asset,
   and generate a round workbook, all through shell URLs; no request goes to `/admin/`.
7. `make check` green (`-n auto`), coverage floors held, `lint-imports` green, `check_help` green
   (guide pages for every new screen), `makemigrations --check` clean.
