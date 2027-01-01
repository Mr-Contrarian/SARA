# Stage 4d brief: setup packages (definitions and client setup, export and import)

Agreed by Caleb: spec 13 stage 4d (2026-12-27, 2026-12-28); layer 2 "client setup" added
2027-01-01; "build the package mechanism in 4d now; the shire pack as its own content stage after
4d" (2027-01-01); a fresh install is "almost completely empty unless having options to opt into
some pre defined value lists during install" (so bundled packages are offered unticked). Stage page:
`projects/sara/stage-4d`. Base: branch `stage-4c-quotes` (not yet merged). Branch:
`stage-4d-packages`. Spec: 5, 5a, 7a, 8, 8a, 11a (rules 2, 3, 7), 11c, 13 stage 4d.

Loop link: a contractor moves its whole setup (definitions, then a client's contract setup) from
one install to another by file, and a new install starts empty with opt-in packages. Scenario
steps: 20 and 21 (new).

## 1. Package file and the providers (core + a new module `packages`)

1. A package is one `.sarapack` file: a zip holding `manifest.json` (format version 1, SARA
   version, layer `definitions` or `client`, name, description, created at, created by, the
   sections it holds with counts) and one JSON file per section; binary files (customer
   template workbooks, the company logo is NOT included) go under `files/`. Records are written
   by natural key (names, codes, keys, paths such as `Group / Sub / Class`), never database ids.
   Reading a file checks the format version (a newer one is refused with a message) and that
   the zip holds only the listed names (no path traversal, size limits: 50 MB total, 20 MB per
   file).
2. Providers (11a rule 7): each module that owns a section registers a package provider in the
   registry: section key, layer, label, dependencies (sections it refers to), `export(scope)` ->
   rows, `preview(rows, install)` -> per row `new`, `same` or `clash` (same natural key,
   different content, with the differing values), and `apply(rows, choices)`. Core owns the
   registry entry point and the core sections. The `packages` module owns the screens, the file
   format and ordering by dependency; it imports core only (providers come through the
   registry); nothing imports `packages`. Add the import-linter contract; no other contract is
   loosened.
3. Import rule: nothing is overwritten unless chosen. Per clash the choice is `Keep mine`
   (default) or `Use the file's`; `Use the file's` on every clash of a section in one click. New
   rows are added. Nothing is ever deleted. One transaction; one audit entry per section with
   counts; a failed row rolls the whole import back and names the row.

## 2. Layer 1: definitions

Sections (each its own provider, in the owning module): class tree (groups and classes at any
depth, aliases, container flag, barcode required, rate variant required), fields (with value
list, subsystem restriction, audience, role), value list groups, lists and items (order kept,
retired items kept retired), frequencies, severity scale presets (read-only presets only; a
contract's scale goes with the contract in layer 2), task list presets (site blank), labour
classes, roles (default rate, minimum, cost rate) and work types. Sheet templates belong to a
contract (11a), so they go in layer 2; record this as a choice.

1. Export screen (Setup > Packages): tick sections (all ticked by default), name and description,
   Download. A section's dependencies are added automatically with a note (task list presets
   need their classes and frequencies).
2. Import screen: upload, then a preview per section: counts of new, same and clash, the clash
   rows with the differing values and the choice per row; Import applies the choices.
3. Records code depends on (ready-made fields and their roles, the Condition list if code refers
   to it, roles and permissions) are not exported as editable definitions when the target already
   has them; they match by key and show as `same` or `clash` like any other.

## 3. Fresh install and bundled packages

1. The shipped data migrations (subsystems and classes, value lists, task list presets, severity
   presets, frequencies, work types, anything else seeded for the demo) stop seeding a fresh
   database. Keep in migrations only what code refers to by key (roles and permissions, ready-made
   fields and their roles, anything a code path looks up by key; list them in the report). Existing
   databases are not changed by this (their migrations have run); do not write a migration that
   deletes data.
2. The removed seed data becomes bundled packages shipped in the repo (`sara/modules/packages/
   bundled/*.sarapack`, built by a management command from a JSON source so they are reviewable
   in git): `Standard frequencies`, `Condition 1 to 5`, `Severity scale presets`, `Work types`,
   `Security systems (demo)` (the current demo subsystems, classes, fields and task list
   presets). Each states what it holds.
3. First-run setup: while an install has no class groups, Home shows `Set up SARA` (Admin only):
   the bundled packages listed with what each holds, all unticked, plus `Import a package file`;
   choosing applies them through the same import rule. After that the same list stays at Setup >
   Packages > Bundled.
4. The demo generator, the scenario, the golden files and every test that relied on seeded data
   load the bundled packages first. Golden files must not change; if one must, explain why in the
   commit and keep the diff minimal (Caleb approves golden changes at merge).
5. Accept (spec 13 4d): a fresh database after `migrate` has no subsystems and no classes.

## 4. Layer 2: client setup

Export per client (Contracts > Clients > a client > Export setup). Sections: the client (code,
name, notes); client class codes and their flags; sites (code, name, level names, site asset ref
prefix; never the next-ref counter: the importing install starts its own); locations (the four
levels); technicians; contracts (all fields, defect category list by key, its severity scale with
levels, sheet templates and columns); work order rules (scope by site code, class group path,
location path); rate lines and contract labour rates (by role path and work type name); customer
templates with their workbook file, columns, header cells, value maps and row filters; saved import
mappings (register import, completed import, task list import choices, classification columns).
Never: assets, rounds, workbook copies, returns, results, defects, quotes, billing lines, fills,
audit, users, passwords (SARA stores none for devices; user passwords never leave).

1. The file embeds the layer 1 definitions the client setup refers to (classes, fields, value
   lists, frequencies) as a definitions part. Import checks each reference against the install:
   present -> used; missing -> offered from the file in the same preview (ticked, because the
   setup cannot work without it); clash -> the usual choice.
2. Importing into an install that already has the client (same code): sections preview as new,
   same or clash like layer 1; nothing is overwritten unless chosen.
3. A site's next asset ref on a new install starts at the prefix's 1, unless the install already
   holds assets at that site.

## 5. Tests and scenario

1. Format: manifest checks, newer version refused, zip with an unlisted or `../` name refused,
   size limits, natural keys only (no ids in any JSON).
2. Providers: each section exports, previews new, same and clash, and applies with both choices;
   dependency ordering; a failed row rolls the import back.
3. Round trip (accept): export every layer 1 section from the demo install, import into a fresh
   database, export again: the two files' JSON sections are identical. A clash is shown and left
   alone unless chosen.
4. Layer 2 round trip: export the scenario's client, import into a fresh database with the
   bundled packages not loaded (the definitions come from the file); plan a round for the same
   site and frequencies: the generated workbook matches the source install's workbook (the golden
   normaliser, ignoring Meta ids and timestamps).
5. Fresh install: no subsystems after migrate; first-run screen lists the bundled packages
   unticked; applying `Standard frequencies` adds exactly those.
6. Scenario step 20 (`test_20_definitions_package`) and step 21 (`test_21_client_setup_package`)
   as 3 and 4, through shell URLs.
7. `make check` green (`-n auto`), coverage floors held, `lint-imports` (new `packages` contract),
   `check_help` (guide page: packages, first-run setup, client setup export), `makemigrations
   --check` clean.
