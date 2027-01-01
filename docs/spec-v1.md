# SARA v1 specification (draft)

Servicing Assurance and Revenue Analytics.
Status: DRAFT for Caleb's review. Source material: Caleb's spoken requirements (2026-12-24) and
public maintenance-standard conventions only. No customer data, files or code from any employer.

## 1. Product

SARA is for small shires and local governments whose building maintenance is done by
contractors (Caleb 2026-12-28). The shire defines each contractor's contract once (the assets
it covers, its task lists, schedules and schedule of rates), generates an offline Excel
workbook for each maintenance round at a site, imports the completed workbook when the round
is finished, and gets out of it one asset register across every trade, servicing assurance
evidence, defects ranked for council approval, priced quotes and the expected cost of each
round. Contractors need nothing but Excel: no app, no login.

A maintenance round is one scheduled maintenance of a site (e.g. the 2027 first-half 6-monthly
service). It can take many site visits over days or weeks; the workbook travels with the
technicians for the whole round and comes back to SARA once, at the end.

Second fits on the same engine: maintenance contractors running the same loop for their own
clients (their ERP stays as it is), and secure sites where technicians may carry an approved
laptop but not phones or tablets (defence, corrections).

Buyer: the shire's works manager (asset owner engaging several contractors and its own
crews). Also: the maintenance contractor (service / operations manager). One engine serves
both; the owner view is stage 4e.

## 2. Users and roles

1. Admin: users, system settings, class tree, field library, value lists.
2. Coordinator: contracts, sites, locations, work orders, rates, sheet templates; generates
   workbooks; imports and approves; raises and issues quotes.
3. Viewer: read-only, runs reports.
4. Technician: no account. Only ever handles the generated Excel workbook.

Every create/change/approve is written to an audit log (who, when, before, after).

## 3. Features (named) and scope

Each feature has a product name used in the UI, the user guide (section 12) and sales material.

1. Contract Builder: clients, contracts, sites, locations (section 5).
2. Class Library: the class tree (default two levels: subsystem > asset class), task lists per
   frequency.
3. Work Order Rules: how assets map to client and contractor work orders (section 6).
4. Sheet Designer: per-contract technician sheet templates (section 7).
5. Round Generator: creates the maintenance round workbook (section 7).
6. Return Review: workbook import with staging, validation, diff and approval (section 9).
7. Asset Register: assets with full history.
8. Rate Card: service and remedial schedule of rates per contract (section 8).
9. Labour Card: labour classes, roles, time bands and contract labour rates (section 8b).
10. Severity Scales: preset and contract defect severity scales (section 8a).
11. Quote Builder: defect quotes from the Rate Card and Labour Card (section 8c).
12. Assurance Report, Defect Report, Billing Report and Billing Export (section 10).
13. Help Mode: in-app user guide (section 12).
14. Local user accounts with the roles above.

Out of scope (v1): phone/tablet app; technician dispatch and scheduling; timesheets; stock and
parts; invoicing (the ERP invoices from the Billing Export); client portal; live API
integration with ERPs or client CMMS; Microsoft 365 / Entra ID sign-in (v1.1); hosted
multi-company SaaS.

## 4. Glossary

- Maintenance round (Round): one scheduled maintenance of one site for the frequencies due in a
  period. One workbook per round, returned once at the end.
- Work order rule: the contract setup that tells SARA which client/contractor work order an
  asset's service belongs to.
- Exception: a row SARA will not price or post without a coordinator's decision.

## 5. Domain model

Names are the model names the build uses. Every table has id, created/updated timestamps and
audit entries.

- Client: name, code, notes.
- Contract: client, name, number, start/end dates, status, parts markup %, GST setting, active
  sheet template, severity scale (8a), multi-frequency rule (6), require client reference to
  issue quotes Y/N (8c).
- Site: client, name, code (unique per client), address, access notes. A site belongs to the asset owner; every contract of the client may service it (4a2).
- Site also holds the names of its four location levels (5a.2).
- Location: site, level 1, level 2, level 3, level 4. Level 1 required; levels 2-4 may be blank,
  filled left to right (no gaps). Unique per (site, levels 1-4).
- ClassGroup: parent (blank = top level), name, order. A user-defined tree of any depth (5a.1).
  A top-level group is a subsystem. Unique name per parent. Global.
- AssetClass: group (any ClassGroup), name, aliases (for import matching), requires_barcode Y/N,
  container Y/N (5a.4), billable Y/N, rate_variant_required Y/N.
- Frequency: code and months (1M, 3M, 6M, 12M, 60M...). Global list.
- TaskList: scope (a preset when site is blank, otherwise a site), asset class + frequency ->
  ordered tasks (text), source preset (when copied). Presets form the shipped library; a site
  gets copies it can edit (same pattern as severity scales, 8a). One per (site, class,
  frequency); one preset per (class, frequency). Task lists are both the technician's on-site
  reference and the work the contractor quotes and invoices against.
- WorkOrderRule: contract, site, class group (any node of the tree; covers every class beneath
  it), frequency, optional location scope (a list of level-1 values, or a level-1 + level-2
  path), client WO number, contractor WO number, valid from/to,
  billable Y/N, billing mode (per_asset | fixed_per_round), fixed amount (fixed mode only).
- Round: site, period label (e.g. "2027-H1"), frequencies due, planned start/end, status
  (planned, issued, returned, approved, closed), workbook versions issued.
- Asset: site, location, asset class, parent (an asset of a container class, 5a.4), rate
  variant, status (active, removed, replaced), replaced_by, system asset ref (SARA-issued, never
  reused), field values (5a.3: one value per active field that applies to its class).
- WorkbookCopy: round, copy number, assigned technician(s), allocation (subsystems, level-1 locations or
  asset list), version, status (issued, returned, imported, void).
- CopyAsset: workbook copy, asset. In v1 an asset belongs to at most one live copy per round.
- Return: workbook copy, uploaded file, uploaded by/at, status (staged, approved, rejected).
- RoundResult: round, asset, source return, frequencies serviced (every frequency due on the
  visit that a work order rule matched, section 6), result, tech initials as written,
  technicians (resolved from the initials on import), date serviced, tech notes (internal, 5a.3),
  field values as returned (the service evidence, 5a.3). One per asset per round: one result
  covers every frequency due on that visit.
- Defect: asset (or location if asset unknown), round, description (customer-facing), severity
  (a level from the contract's scale), status (open, quoted, approved, rectified, closed),
  needs_inspection Y/N, material required, labour required, plant/equipment required (the
  technician's on-site estimate, internal; 8c starts a quote from them).
- SeverityScale, SeverityLevel: 8a.
- LabourClass, LabourRole, WorkType, ContractLabourRate: 8b.
- RateLine: contract, kind (service | remedial), asset class, frequency (service only),
  variant (blank or text), unit price, description.
- Quote, QuoteLine: 8c.
- Field: key (slug, unique), label, type (text | number | date | yes/no | list), value list
  (type list only), role (optional, 5a.3), applies to (class groups and/or classes; blank = every
  class), unique Y/N (barcode-like fields), description, active, audience (customer | internal;
  5a.3). Global library (5a.3).
- ClientClassCode: client, class group or asset class (exactly one), code. The client's own
  classification code for a subsystem or class; unique per (client, group or class). Shown on
  reports and the billing export (section 10).
- BillingLine (Stage 4): written when a round's results are approved; one per result per
  matched work order rule, plus one per fixed-price rule per round. Holds copies of the contract
  number, client WO, contractor WO, asset ref, class, client codes, frequency, qty, unit price and
  total as they were at approval, so a later rate or name change never rewrites what was billed.
- ValueListGroup: name, order. A folder for value lists; no behaviour. Global.
- ValueList: group, key (slug, unique), name, active. Global (shared by every contract).
- ValueListItem: list, value, order, retired_at (never deleted; 7a).
- SheetTemplate, TemplateField: section 7. TemplateField: template, column (a core column or a
  Field), label override, order, hidden, required, read-only.
- Manufacturer: name, aliases, needs review (set when an import added it). The suggestion list of
  the ready-made Manufacturer field; lenient (Caleb 2026-12-30): an unknown make is accepted as
  written and added; aliases catch variant spellings on import; the admin cleans up by merging.
- Technician: initials, name. Global list (no login).
- HelpTopic: section 12.

Integrity rules (Caleb, 2026-12-26; docs/design/data-model.md section 5):
1. The evidence chain is never deleted by cascade: deleting a client, contract, site, asset,
   round or return that service results, defects or billing lines depend on is refused. Clients
   and contracts are made inactive instead.
2. No fact is stored twice where the copies could disagree: an asset's site is its location's
   site; a work order rule's site belongs to the rule's contract's client; a round's contract belongs
   to its site's client (redundant columns are removed or checked by the database).
3. A work order rule's location scope is a set of links to locations (level-1 or level-1 +
   level-2 rows of core_location), never typed text, so renaming a location cannot silently
   stop a rule matching.
4. A defect's asset, location and round belong to the same site; a quote's defects belong to the
   quote's contract (checked by the database).
5. Aliases of asset classes and manufacturers live in their own tables, each alias unique, so
   import matching can never find two candidates.

## 5a. User-defined asset model

Rule: the coordinator defines what assets are and what is recorded about them, without code.
SARA fixes only the core columns its own logic computes on (5a.5).

1. Class tree. ClassGroups form a tree of any depth; asset classes hang off any group. The
   shipped default is two levels (subsystem > asset class). A top-level group is a subsystem:
   the workbook has one sheet per subsystem (7.1). Work order rules, task-list reports and
   allocation can name any group and cover every class beneath it. Where two classes on one
   sheet share a name, the workbook shows the path below the subsystem (e.g. "Panels / Power
   supply").
2. Locations. Every location has four levels. Each site names its levels (shipped default:
   Building, Level, Area, Room); a level with a blank name is unused on that site and its
   column is left out of that site's workbooks. Workbook dropdowns for levels 2-4 depend on the
   levels above them (7.2).
3. Fields. Everything recorded about an asset beyond the core columns is a Field from the global
   field library: key, label, type, optional Value List (7a), the classes it applies to, and an
   optional role. Ready-made fields ship as ordinary fields that can be renamed, restricted to
   classes or retired: Description, Manufacturer (list from the Manufacturer register, aliases
   on import), Model, Serial, Barcode (role barcode, unique per client), Condition (Value List Condition:
   Good, Fair, Poor), Notes, Date installed (date, optional) and Client asset ID (role
   client_asset_id: the client's own asset id; read-only on the sheet by default). A value returned in a workbook is kept twice: as service
   evidence on that round's RoundResult, and as the asset's current value in the register. Values
   are stored per record as typed JSON keyed by field key and validated against the field's type
   on every write; a retired field keeps its stored values and history.
   Roles: a fixed list SARA knows (barcode, manufacturer, model, serial, plus the roles reports
   ask for) so logic and reports find a field whatever the coordinator calls it. One active field
   per role.
   Audience: every field is customer (shown on customer-facing reports, exports and quotes) or
   internal (shown only on internal screens: Return Review, the quote builder, the register on
   screen). Creating a field requires choosing it; nothing is pre-selected. Ready-made fields
   ship set (tech notes and the defect estimates internal; the rest customer). Reports read the
   setting when they render, so changing it moves no data. The technician's workbook shows every
   field whatever its audience.
4. Containers (parent barcode). A class marked container (rack, cabinet, panel enclosure)
   requires a barcode. Any asset may name a parent: an active container asset on the same site.
   Every asset carries its own barcode; the parent link, not a shared barcode, ties a cabinet's
   contents to it. Containers may nest (rack > sub-chassis); a cycle is refused. Searching the
   register for a container's barcode shows the container and every asset inside it, at every
   depth. A child at a different location from its parent, and removing a container that still
   has active children, are exceptions on import (9).
   Suggested parent: for an asset with no parent, SARA suggests containers by location. It
   looks for active container assets on the same site whose location equals the asset's full
   location path; if there are none it drops the deepest filled level and looks for containers
   at exactly that shorter path, and so on up to level 1. The first level with any container
   gives the suggestions (all of them, sorted by barcode); none at level 1 means no suggestion.
   Example: perimeter cabinet at Building > Zone 3 (level 3) and its contents at
   Building > Zone 3 > EC Cabinet 3 (level 4): no container at level 4, so the level-3 cabinet
   is suggested. A comms-room rack and its contents share the full path, so the rack is found at
   the first step. A suggestion is never applied on its own: the coordinator accepts it (one at
   a time, or in bulk where each asset has exactly one suggestion) on the asset screen, on a
   register bulk action, and for new assets in Return Review. The workbook itself offers the
   site's container barcodes in the parent dropdown (7.2), and the technician can filter the
   sheet by location (7.6) to find a container's barcode; per-row suggestions need logic Excel
   can't run without macros. Containers do not restrict what they hold (aging sites mix
   everything).
5. Core columns (fixed; the engine computes on them): asset ref and row checksum (hidden),
   location levels, subsystem, asset class, parent barcode, rate variant (only where the class
   requires one), result, tech initials, date serviced, tech notes (internal), defect
   description, defect severity, defect material, labour and plant/equipment required
   (internal).
   A template can rename their labels and reorder them but not remove the ones the engine needs
   (location level 1, subsystem, asset class, result).
6. Reports state what they need: core columns and field roles. A report is offered when every
   core column it needs exists and every role it needs has an active field; otherwise it is not
   listed and its page answers 404 (stage 4 brief 6.1 and 13.11; the "unavailable with the
   missing roles named" list is not built).

## 6. Work Order Rules (no WO on the sheet)

The technician never sees or picks a work order. For each RoundResult, SARA derives it:

1. Candidate rules, for each frequency due in this round: same site, a class group containing
   the asset's class, that frequency, valid on the service date. A site usually has one batch of
   rules per subsystem and frequency.
2. If a rule has a location scope, it matches only assets inside that scope.
3. Exactly one rule must match per frequency. Overlapping rules are refused when the coordinator saves them
   (same site + frequency + class groups where one contains the other, with intersecting
   scope and dates).
4. When several frequencies fall due in one round (e.g. 6M and 12M), the asset gets one result
   covering all of them and each frequency is billed separately under its own work order
   ("bill each frequency", the default). Per contract option: "higher frequency supersedes"
   (billed once, under the highest frequency due; 12M covers 6M).
5. No match, or a non-billable rule: the row is still recorded and goes to the exceptions list.
   SARA never guesses.

## 7. Sheet Designer and Round Generator

A sheet template (per contract, one active) lists the workbook's columns: core columns (5a.5)
and Fields from the library, each with label override, order, hidden, required and read-only.
A Field column appears on a subsystem sheet only if the Field applies to a class on that sheet.
Columns are read back on import by the key in each sheet's hidden row 1, never by position.

Hidden on every row: asset_ref (blank for new rows), row checksum.

A Round is issued as one or more workbook copies. Generated with openpyxl, no macros, no VBA;
target Excel is Microsoft 365. Several technicians and several days can work in a copy;
tech_initials and date_serviced are per row.

Allocated copies (v1): the coordinator splits the round's assets between copies by subsystem,
location level 1, or a picked asset list; each asset is in exactly one copy; each copy is
stamped with its technician(s). A single-tech round is a round with one copy. Each copy is
returned and imported on its own (section 9). Shared copies (every tech gets the whole round,
overlaps resolved on import) are v1.1; the data model supports them from day one.

1. Sheet per subsystem (top-level class group), pre-filled with the site's active assets under
   it, sorted by location, plus a block of blank rows for new finds.
2. Dropdowns (data validation from the hidden Lists sheet): location level 1, levels 2-4
   (each dependent on the levels above via named ranges), asset_class (classes under the sheet's
   subsystem), parent barcode (the site's container barcodes; a value not in the list warns but
   is allowed, so a container found in the same round can be named), result, tech_initials
   (warns but allows several initials joined with "/", e.g. "AB/CD", resolved on import),
   defect_severity, and every list-type Field (its Value List).
3. Result values: Pass, Fail - defect raised, Not tested - no access, Not tested - other,
   Removed, New asset.
4. Tasks tab: the site's task lists for the technician to read, with columns Subsystem, Asset
   class, Frequency, Step, Task and an AutoFilter (filtering allowed under protection). Only
   classes on the copy, and only (class, frequency) pairs that a work order rule of the site
   covers for a frequency due; under "higher frequency supersedes" only the highest frequency
   due per class.
5. Help tab: a one-page technician guide (how to fill in rows, add new assets, raise defects).
6. Protection: header, key and read-only columns locked; only input cells editable; sheets can't
   be added or renamed. Every subsystem sheet has an AutoFilter on its label row (row 2) over all
   rows, and sheet protection allows filtering (not sorting, inserting or deleting rows), so a
   technician can filter by location and copy a container's barcode. Slicers are not used:
   they need Excel tables and openpyxl cannot write slicers.
7. Hidden Meta sheet: round id, copy number, workbook version, template version, generated
   timestamp, checksum. A re-generated workbook supersedes older versions; importing an old
   version is refused.

Results are recorded per asset. Failed tasks are described in the defect text.

### 7a. Input modes and Value Lists

1. Every column has an input mode: read-only (pre-filled from the register, locked); free text,
   number, date or yes/no (Excel validation); or dropdown. Core columns have fixed modes; a
   Field's mode follows its type.
2. Value Lists are global, shared by every contract, and filed in Value List Groups (folders
   only, e.g. a group "Assets"). An item is never deleted: retiring it hides it from new
   workbooks, and an import accepts any item not retired when the copy was generated.
3. A dropdown reads a named range `SARA_VL_<list key>` on the hidden Lists sheet, built from the
   list's items not retired, in item order.

## 8. Rate Card, Labour Card, Severity Scales, Quote Builder

Service rates: RateLine(kind=service) keyed by contract + asset class + frequency + variant.
If an asset class has rate_variant_required, the asset must carry a variant, otherwise the row
is an exception. No rate found = exception, never $0.

Fixed lump sums: a WorkOrderRule in fixed_per_round mode bills its fixed amount once per round
(when the round is approved), however many site visits the round took. Its assets are still
recorded and appear in the Assurance Report; on the Billing Report they are listed under the
lump sum at $0 each with no exception. A contract can mix per-asset and fixed rules.

Remedial rates: RateLine(kind=remedial) for per-item supply/install prices, labour (8b) and
parts markup %.

### 8a. Severity Scales

- SARA ships reference scales (read-only presets) that a coordinator copies into a contract and
  edits: e.g. "Critical / Non-critical / Recommendation", "Priority 1-4 with response times",
  and a fire-industry style "Critical defect / Non-critical defect / Non-conformance".
- SeverityScale: name, source preset (if copied). SeverityLevel: scale, rank (1 = most urgent to 5, unique per scale, may skip), name,
  description, target response (hours, optional), colour. A scale holds at most 5 levels.
- Each contract uses one scale; the workbook dropdown and reports use that contract's levels.

### 8b. Labour Card

Modelled on how Simpro (labour rates with schedule-rate multipliers), AroFlo (work types) and
Business Central (resource groups, work types, project-specific prices) handle it:

- LabourClass: e.g. Service, Install, Project.
- LabourRole: child of a class, e.g. Service > Senior Technician. Default hourly rate, minimum
  charge (hours), optional cost rate (for margin later).
- WorkType: time band with a default multiplier, e.g. Normal 1.0, After hours 1.5,
  Weekend/public holiday 2.0. Company-wide.
- ContractLabourRate: contract + role + work type (blank = all bands). Either an explicit
  hourly rate (for contracts that publish flat after-hours rates) or a rate override with the
  multiplier applied.
- Rate lookup for (contract, role, work type), first match wins:
  1. ContractLabourRate for that role and work type: explicit rate, used as is.
  2. ContractLabourRate for that role, all bands: rate × work-type multiplier.
  3. Role default rate × work-type multiplier.
- Labour line price = looked-up hourly rate × max(hours, role minimum charge).

### 8c. Quote Builder

1. Coordinator selects open defects (by site, round or subsystem) and builds a quote; each
   defect's material, labour and plant estimates from the technician are shown beside it as the
   starting point. Each line
   is a remedial rate line × qty, a labour line (8b), or a part at cost + markup.
2. Defects flagged needs_inspection are kept off the quote and listed separately as "to be
   quoted after inspection" (under-quote rather than over-quote).
3. A quote can't be issued without a client reference (WO/PO number) when the contract has
   "require client reference to issue" set (default on).
4. Status: draft, issued, approved, rejected, expired. Approved quote moves its defects to
   approved; rectification is recorded manually in v1.
5. Output: quote PDF and Excel, GST shown per contract setting.

## 9. Return Review (import)

1. Upload a workbook copy when that technician's share is finished. SARA checks the Meta sheet
   (right round and copy, current version, untampered). Copies are imported independently; the
   round stays open until every copy is imported or the coordinator closes it, and assets no
   copy reported are listed as not reported.
2. Each row is parsed into a staging record and validated: required fields, dropdown values,
   location exists (or flagged new location), field types and Value List items, barcode rules,
   manufacturer name or alias resolution (an unknown make is added to the register, needs
   review, never an exception), duplicate values in a unique field (exception), parent
   barcode resolves to a container in the register or on another row of the same return
   (otherwise an exception).
3. Diff shown before anything is written: new assets, changed attributes, removals, results,
   defects, exceptions (unmatched WO rule, invalid rows, assets not reported).
4. Coordinator fixes or accepts each exception, then approves. On approval: new assets get a
   system asset ref; RoundResults and Defects are created; asset history updated.
5. A row deleted by the technician means "not reported", never "removed". Removal only via the
   Removed result.
6. Exceptions are resolved with fixed actions only (Caleb, 2026-12-26): accept, skip the row, or
   pick the right class or location. Manufacturers raise no exception (section 5, lenient
   register). Anything else: reject the return; the technician corrects the same file and it
   is uploaded again. Editing cells in Return Review is later (section 16).
7. Field realities (Caleb, 2026-12-27): technicians discover locations on site, so the
   workbook's location dropdowns warn rather than refuse, and a typed location comes back as a
   new location for the coordinator to confirm. An exception fixed once can be applied to every
   exception like it, and routine kinds accepted in one step. A return can be sent back: the
   technician gets his own file with each problem cell highlighted and commented, fixes it in
   place, and it is uploaded again.

## 10. Reports

1. Asset Register report: by site/location/class group, with status, last serviced date, the
   work order(s) covering each asset (one per frequency, from the work order rules; customer
   asset registers require it), every active field as a column, and container search by
   barcode (5a.4).
2. Assurance Report: per round and per period, assets due vs serviced vs not tested (with
   reason) vs not reported, coverage % per site and subsystem; can be grouped by attendance date
   and technician initials.
3. Defect Report: open defects by severity and location; quote status.
4. Billing Report: per round, per work order, priced lines and lump sums with totals;
   exceptions listed separately.
5. Billing Export: CSV of billing lines for ERP import (contract no., client WO, contractor WO,
   asset ref, class, SOR code, frequency, qty, unit price, total; lump sums as one line per rule).
   Each line carries the customer's SOR code and rate description from its rate line (4a4).
6. Billing summary (4a4, customer templates only): per round, one row per client WO, subsystem,
   class, frequency, variant, unit price and SOR code, with the count and count x unit price;
   lump sums are not summarised; the header `total` is the sum of the rows.
7. Service summary (4a5-1): serviced assets counted per site, client work order, subsystem, class and
   frequency, from approved returns (a result without a work order shows as `(no work order)`). The
   customer template `service_summary` takes a round scope or a site scope (all results of the site's
   rounds) with the same counts as the report, written as numbers. Round reports take their work
   order numbers from the round (set per round: imported from a sheet or typed in a grid), which
   are fixed once a return is approved.

Customer report templates (built in stage 4a3, section 13): a client's own Excel template for the
round handover, asset register, defect report or billing report is uploaded once and filled from
the same data sources as the reports above, with rows in the matching report's order (the asset
register fill sorts by location path, class name, asset ref). The file's other sheets, styles,
lists and formulas are left as issued, columns whose template data row holds a formula are never
written, each fill is recorded with its fill report, and templates belong to the client's data,
never to the repo.

Customer-facing reports and the billing export leave out internal fields (5a.3). The billing
export also carries the client asset ID and the client classification codes where set.

All reports export to Excel and PDF. Reports render as server-side HTML pages (Django
templates, no internet-loaded scripts or fonts); PDF is produced from the same HTML and Excel
from the same data.

Report data sources: each report is built on named data sources that modules publish through
their `api.py` and declare in the registry (11a.7), each returning rows with typed, labelled
columns (custom fields included). The v1 reports are fixed layouts over these sources; a later
Report Builder module (section 16) reuses the same sources without changing any other module.

## 11. Platform and non-functional

- Django + Postgres + openpyxl; server-rendered UI. One app shell (11c) holds every user
  screen. Setup screens start on the Django admin and move into the shell before v1 (stage 4b);
  in v1 the Django admin is a system-administrator tool only, not part of the product UI.
- Packaged as Docker Compose; one company per install, hosted by the contractor on their own
  server or cloud tenancy. Runs with no internet access; no telemetry.
- Backups: SARA backup and restore commands over the Postgres dump, with stored files (stage
  5); workbooks stored with each round.
- Demo data: the product demo is a backup of an install Caleb builds through the screens,
  loaded into a separate demo database (stage 5). The code generator of fictional clients,
  sites and assets stays as test data for the scenario, graders and golden files. No real data
  in the repo.

## 11a. Module architecture (separation of responsibilities)

Rule: every module (a "blade") owns its own code, data and tests. A new module, for example a
future Handover module that turns a sold install scope into service assets and work order rules,
is added without changing any line of another module's logic (workbook generation and import
included). The only shared edits allowed are registering the module (one settings line) and the
module's own menu, help and report entries through the registry below.

1. Layout: one Python package per module under `sara/modules/<module>/`, each a Django app with
   its own models, migrations, services, views, templates, guide pages and `tests/`. Shared code
   lives only in `sara/core/`.
2. Core (`sara/core`) owns the shared records every module needs: Client, Contract, Site,
   Location, AssetClass, Frequency, Manufacturer, Technician, Asset, Round, Defect,
   SeverityScale and SeverityLevel (8a: defects, workbook dropdowns and reports all use them),
   ClassGroup, Field, ValueListGroup, ValueList, ValueListItem (5a, 7a: workbook generation,
   import and the register all use them), users and roles, audit, HelpTopic, the Help Mode framework and the module registry. Core
   imports no module.
3. v1 modules and what each owns:
   - class_library (Class Library): TaskList.
   - work_order_rules (Work Order Rules): WorkOrderRule and the derivation of section 6.
   - rounds (Sheet Designer, Round Generator): SheetTemplate (per contract, one active),
     TemplateField, WorkbookCopy, CopyAsset, workbook generation.
   - returns (Return Review): Return, staging, validation, diff, approval, RoundResult.
   - pricing (Rate Card, Labour Card): RateLine, LabourClass, LabourRole, WorkType,
     ContractLabourRate.
   - quotes (Quote Builder): Quote, QuoteLine.
   - billing (Billing): BillingLine, written when a return or round is approved (stage 4).
   - reports (Assurance, Defect, Billing Reports, Billing Export): read-only; owns no tables.
4. Public interface: each module exposes `api.py` (query and command functions with typed
   inputs and outputs) and `events.py` (the events it publishes). Another module may use only
   those two files, never its models, services or templates. A cross-module foreign key points
   at a core model, or (by Django string reference, e.g. `"rounds.WorkbookCopy"`) at a model of
   a module this one may depend on under rule 5; never the other way.
5. Allowed dependencies (one direction, no cycles): every module -> core;
   rounds -> class_library; returns -> rounds, work_order_rules; quotes -> pricing;
   billing -> returns, rounds, work_order_rules, pricing (api.py and events.py only; it listens to
   returns' `return_approved` and `round_approved`); nothing imports billing except reports and
   the demo (api.py only); reports -> any module's api.py. Workbook generation (rounds) and import (returns) depend on
   no pricing, quoting or report code: checks that belong to pricing (e.g. "unpriced" in the
   Return Review diff) reach the review screen through providers registered in core (rule 7).
6. Events: a module that must react to another (for example Handover creating assets when a
   job is handed over, or reports refreshing when a round is approved) subscribes to published
   events (`round_approved`, `asset_created`, `asset_removed`, `defect_raised`, ...) instead of
   being called by the publisher. The publisher never knows its subscribers.
7. Registry: each module's AppConfig declares its menu entries, permissions, help pages and
   report providers, exception providers and data sources (section 10); core builds the menu, Help Mode index, report
   list and the Return Review exception list from the registry. Each report provider declares the core
   columns and field roles it needs (5a.6).
8. Enforcement: the boundaries in 4 and 5 are written as import-linter contracts in the repo and
   checked by the test suite (section 11b); a forbidden import fails the build.
9. One repository and one database. A module is extractable to its own installable package
   later because of rules 1-5; separate repositories are not used in v1 (they add version
   pinning between modules without adding isolation the contracts do not already give).

## 11c. App shell and navigation

1. One base layout for every user screen: header (product name, install's company name, user
   menu with Help Mode toggle and sign out), a left menu, the page, and a footer with the
   version. No internet-loaded scripts, fonts or stylesheets; everything ships in the install.
2. The left menu is built by core from the registry (11a rule 7), never hard-coded. Each menu
   entry a module declares names a section; core shows sections in a fixed order (Setup,
   Contracts, Rounds, Returns, Quotes, Reports, Admin), entries within a section in the order
   declared, and hides entries the user lacks the permission for. A new module adds menu
   entries without editing core or any other module.
3. The menu groups by job, not by database table. Setup: class tree, fields, value lists,
   manufacturers, severity scales. Contracts: clients, contracts, sites and locations, work
   order rules, rate card, labour card, sheet templates. The exact entries follow each stage.
4. Stage 3 builds the shell and puts Return Review and the existing Rounds screens in it.
   Stage 4b moves every setup screen out of the Django admin into purpose-built forms in the
   shell (asset screen, class tree, field library, value lists first).
5. Navigation (decided 2026-12-26, "hybrid"): a dark icon rail down the left holds Home and one
   icon per section. Clicking a section icon opens a flyout over the page listing that
   section's entries (from the registry) without leaving the page; clicking again or outside
   closes it. Home shows one tile per section (name, one-line purpose, opening a section page
   that lists its entries) and a "Needs you" list of waiting work. Modules contribute "Needs
   you" items through the registry (for example returns awaiting review, assets with a
   suggested parent, rounds due back), filtered by permission. There is no permanent menu tree.
6. Visual standard (one shared stylesheet of CSS variables; no per-screen colours or fonts):
   dark header and rail, light grey page, white panels, one teal accent (#0e7c7b) for primary
   actions and the current place, amber (#b86e00) for anything needing attention, red
   (#b3261e) only for errors, green (#2e7d32) only for done. Font stack "Segoe UI", system
   sans, Arial, shipped with the OS (no web fonts). Each user sets text size (Small 13 px,
   Normal 14 px, Large 16 px) and density (Comfortable, Compact); both are saved per user and
   every screen scales with them. Status is always a badge from one shared set.
7. Two screen patterns, built once in core and used by every module:
   - List screen: title, primary action top right, filter box and filters, one grid
     component, rows open the record. Each user can choose, reorder and resize the grid's
     columns; the choice is saved per user per screen.
   - Record screen: breadcrumb, title with status badge, actions top right, a jump list of the
     record's panels on the left, and the panels themselves (a lifecycle strip where the
     record has stages, for example a round: Planned, Allocated, Issued, Returned, Reviewed,
     Closed).
8. Screens are drawn from a declared layout (the panels of a record screen, the fields and
   blocks in each panel, and which panels are required), not hand-written page by page, so a
   later Edit mode can reorder and hide panels and fields without rewriting screens. Edit mode
   itself is not in v1 (section 16); in v1 the layout is fixed apart from the list columns of
   rule 7.
9. Add beside the list (Caleb, 2026-12-27): adding a record never opens a blank page that
   hides what already exists. One shared component in core, used by every list screen in
   Setup and Contracts (and by any later module without extra code):
   - Tree records (class groups and classes, locations): the tree stays visible; Add opens an
     inline row under the selected node, which sets the parent; after saving, the new item
     shows in the tree and the add row stays open under the same parent for the next one.
   - Flat lists (fields, value lists and items, frequencies, technicians, manufacturers, rate
     lines, client class codes, work order rules): an add row at the foot of the visible list;
     after saving it stays open for the next.
   - Records too large for a row (client, contract, site with its level names, sheet
     template): a side panel over the list, never a separate page; the list stays visible.
   - Edit in place (flat lists): click a cell and type; Tab moves to the next cell, Enter to
     the next row; each cell saves on its own; a refused value shows its message on that cell;
     every edit is audited as usual (for example client class codes typed into the Code column).
   - Drag to reorder: every ordered list or tree (sheet template columns, value-list items,
     class groups and classes among siblings, frequencies, any later ordered list) is reordered
     by dragging rows, with move up / move down as the keyboard equivalent; order numbers are
     not shown. One drop saves the whole new sequence in one transaction and one audit entry.
     Dragging never changes a parent: moving a node to another parent is an explicit "Move
     to..." action, which shows what the move affects (assets, sites, work order rules that
     cover it under the old and new parent) before it is confirmed.
10. The visual reference is `docs/design/shell-mockup.html` (fictional data, opens in a
   browser). Screens follow its layout, patterns and tokens; they need not match it pixel for
   pixel. Where the mock-up and this section differ, this section wins.

## 11b. Automated regression testing

Rule: a change in one module cannot silently change another module's behaviour or any
generated or imported workbook. Every check below runs with one command (`make check`) and must
pass before any commit to a stage branch and before every merge to main.

1. Unit tests per module, in the module's own `tests/` (pytest + pytest-django), against a real
   Postgres test database. Tests obey the module boundaries of 11a.4-5
   like production code (the import-linter contracts do not exempt `tests`).
2. Interface tests: every function in each module's `api.py` and every event in `events.py` has
   tests pinning its inputs and outputs. A module may change its internals freely; a change to
   its interface tests is an interface change and is called out in the commit message.
3. Golden-file tests (the main regression net):
   - Workbook generation: a fixed demo seed generates rounds whose workbooks are normalised to
     JSON (sheets, cell values, data validations, protection, hidden rows/sheets, column
     widths, the Meta sheet minus timestamp and checksum) and compared with committed golden
     files.
   - Workbook import: committed filled workbooks (fictional, covering new, changed, removed,
     deleted, invalid rows and two allocated copies) produce a diff and results compared with
     golden JSON.
   - Pricing and reports: Billing Report totals, quote lines and exception lists for the demo
     data compared with golden JSON whose figures were checked by hand once.
   - Golden files change only through an explicit `--update-golden` run; the resulting diff is
     part of the commit and needs Caleb's approval at merge.
4. End-to-end scenario: one test runs the whole cycle on demo data (set up contract -> generate
   a round in two copies -> fill both programmatically -> import -> approve -> reports -> quote)
   and checks the hand-calculated totals.
5. Architecture and housekeeping checks: import-linter contracts (11a.8), `manage.py check`,
   `makemigrations --check` (no missing migrations), the Help Mode key check (section 12),
   pinned requirements.
6. Property tests (Hypothesis) for the rule engines where hand cases miss edges: work order
   rule overlap and derivation, multi-frequency billing, labour time-band lookup.
7. Every fixed bug gets a test that fails before the fix, named after the bug.
8. Coverage report per module (pytest-cov); a module below 85% line coverage fails `make check`.
9. Where it runs: locally in the build VM before each commit; on every push to the private
   GitHub repo through GitHub Actions with a Postgres service; and independently by the
   supervisor's grader on the host at each stage's acceptance. Opening the generated workbook in
   real Excel stays a manual acceptance step per stage (openpyxl cannot prove Excel opens it).

## 12. Help Mode and user guide

- The user guide is Markdown in the repo (docs/guide/), one page per feature in section 3, with
  headed sections for each screen and field group. It ships inside the install (works offline).
- Every screen and form section carries a help key (e.g. labour-card.work-types). A user turns
  Help Mode on from their profile menu; a "?" icon then appears beside each keyed element.
  Clicking it opens a side panel with that guide page scrolled to the matching heading.
- HelpTopic: key -> guide page + heading anchor. Built from the guide's headings; no database
  editing.
- A test fails the build if any help key in the templates has no guide heading, or any feature
  in section 3 has no guide page.
- Guide pages are drafted by the build agent as each feature ships and reviewed by Caleb.

## 13. Build stages and acceptance

1. Skeleton: core and module packages (11a), models, admin setup screens, demo generator, help
   framework, module registry, `make check` with every check in 11b that applies so far
   (import-linter contracts, golden-file harness, CI workflow). Accept: a fictional client
   with 2 sites, 3 subsystems, classes, task lists, rates and WO rules set up without code; Help
   Mode opens the right guide section on at least one screen; a test module that imports
   another module's models directly makes `make check` fail.
2. Round Generator: Accept: a workbook for a round with 2 frequencies due opens in Excel with
   all dropdowns and protection working, no macro warnings.
2b. User-defined asset model (5a, 7a): Accept: on a fresh install, without code, a coordinator
   builds a three-level class tree, names a site's location levels, creates a Value List in a
   group, a list Field restricted to one subsystem and a container class; demo data moves to the
   new model with every Stage 1 and 2 test still meaningful; a generated workbook opens in Excel
   with the site's level names, dependent level dropdowns, the Field only on its subsystem's
   sheet and a parent-barcode dropdown of container barcodes.
3a. App shell (done). 3b is split (Caleb, 2026-12-26):
3b-1. Model to workbook: integrity rules, field inventory model changes, task lists per site,
   workbook format 3, end-to-end scenario steps 1 to 3 (docs/briefs/stage-3b1.md). Accept: the
   brief's section 9. Rounds may use work_order_rules.api (Caleb, 2026-12-26).
3b-2. Return Review (workbook back into SARA): Accept: field values are stored as evidence and as the register's current
   value; a child naming a container added in the same return is linked to it; round trip of a filled workbook with new, changed, removed, deleted
   and invalid rows gives the correct diff, and approval updates the register; a round issued
   as two allocated copies imports each copy separately (docs/briefs/stage-3b2.md). The
   Assurance Report's split by date and initials moves to stage 4 with the other reports
   (Caleb, 2026-12-26).
3b-3. Field realities (Caleb, 2026-12-27): location dropdowns warn instead of refuse; a sheet for
   every subsystem the site's work order rules cover, even with no assets yet; demo data for
   every demo subsystem; fix once for all similar exceptions and accept routine ones in one step;
   send a return back to the technician as his own file annotated; asset list filters per
   location level (docs/briefs/stage-3b3.md).
4. Billing lines and reports (thin; Quote Builder moved to 4c, Caleb 2026-12-27): Accept: the
   Assurance Report groups by attendance date and technician initials; Billing Report totals
   (per-asset and lump sum) match a hand calculation on demo data; unpriced items show as
   exceptions; the four reports and the billing export run on demo data.
4a2. Sites belong to the asset owner (Caleb 2026-12-28): Site moves from Contract to Client; a
   contract covers a site through its work order rules (contract, site, class group), so one
   site, one location tree and one asset list serve every contract and in-house crew that
   maintains it. Severity levels gain a common priority rank (1 = most urgent) so defects from
   contracts with different severity scales sort together. Accept: one demo site serviced
   under two contracts (security and Emergency Lighting, DEMO-ELE) with one asset list; each
   round carries one contract; rounds, workbooks, returns, billing and the four reports work per
   contract on it; the Defect Report sorts both contracts' defects by priority rank. There is no
   data migration: the schema migration refuses to run over existing sites or rounds (reset the
   database or demo data first).
4a3. Customer report templates (Caleb 2026-12-31): a client's own blank Excel template is
   uploaded once and SARA fills it, leaving every other sheet, style, list and formula as the
   customer issued it. Template kinds: round handover (one row per asset in a round), asset
   register (per site), defect report, billing report. Per template: the sheet to fill, the first
   data row, header cells (single cells filled once from the report's scope), and a column map
   per column letter: a SARA value, fixed text, or nothing; with optional joins (location path
   with chosen separators), yes/no from the round, value maps (SARA value -> the customer's
   word), number and date formats. Columns whose template data row holds a formula are never
   written. An Excel table around the data area is resized and its formula rows extended.
   Templates are data in the customer's database, never in the repo. Editor: one app-shell
   screen (11c rules). Out: per-task readings, photos sheets, formulas written by SARA.
   Accept: scenario step 10 fills a fictional customer template from a demo round and from the
   demo defects, matching golden files cell by cell, other sheets unchanged. As built: the editor
   maps each column to a source (the billing quantity source is `qty`); a fill resizes the Excel
   table and copies formats, dropdowns and formula rows down to the new rows; where copied rows land
   on template rows that already exist, the style at that position is kept.
4a4. Register import, SOR codes, billing summary, condition 1 to 5 (Caleb 2026-12-31): upload a
   site's existing spreadsheet register (.xlsx/.xlsm), map its headings once per client (saved,
   matched by heading text), resolve unknown classes, list values and codes once (remembered),
   preview, import with undo until the site's first round. Rate lines gain the customer's SOR
   code; customer templates gain a grouped billing summary (count x rate per work order, class,
   frequency); location paths gain per-level separators; the shipped Condition list becomes
   1 to 5 (1 best). Accept: scenario step 11 (brief stage-4a4).
4a5. Completed-round import (Caleb 2026-12-31), split in two (Caleb 2026-12-31):
   4a5-1. Completed rounds in: a round planned in SARA takes a completed workbook in the
   customer's or contractor's own format (result columns mapped once and saved) as a normal
   return through exceptions and approval; rows match the register on the site's own asset ref
   (unique per site; new assets continue the site's prefix and counter); the import takes one
   service date per round. Client work order numbers are set per round (imported from a sheet or
   typed in a grid; a rule's own numbers seed the first round) and round reports take them from
   the round. A Service summary report counts serviced assets per site, client work order,
   subsystem, class and frequency (the report Caleb needs most). Brief: docs/briefs/stage-4a5-1.md.
   Accept: scenario step 12. A numbers sheet lists `No rule for <subsystem> <frequency>.` lines
   without blocking Save (the matched lines save); `Two numbers for <subsystem> <frequency>.`
   saves nothing. The round screen links `Import numbers` and `Import a completed workbook`
   (Coordinators and Admins). 1500 completed rows preview and stage in under 20 s.
   4a5-1b. A customer template for an asset report (round handover, asset register, defects) can
   leave out rows: one column source and a list of values, matched on trimmed text without regard
   to case, `(blank)` for an empty cell; the header cells are worked out from the rows that are
   kept and the fill report says how many rows were left out. Billing and service summary
   templates take no filter. Rounds are planned on a Plan a round screen (site, contract, period
   label, frequencies, planned dates) and can no longer be added in the admin. Brief:
   docs/briefs/stage-4a5-1b.md. Accept: scenario step 13.
   4a5-2. Reference sheets in: a simple rate card import (class, frequency, unit price; SOR code
   optional, Caleb: SOR codes are not important); a task list import from a job plan sheet
   (subsystem, class, frequency, task number, task text, active flag) into site task lists; a
   client classification sheet (client class code, subsystem, asset type, barcode Y/N, group
   Y/N, make/model/serial required Y/N) loads the client's class codes and their flags; missing
   required details are flagged on the customer handover. Brief to follow.
4b. Setup screens in the app shell (11c): Accept: every task in the Stage 1 and 2b acceptance is
   done from shell screens without opening the Django admin; the left menu shows only the
   shell; a module added in a test registers a menu entry that appears in its section and a
   list screen that gets add-beside-the-list (11c.9) with no code of its own; every setup and
   contract list screen follows 11c.9; client class codes are entered by typing into the Code
   column of the list; sheet template columns are reordered by drag and the generated workbook
   follows the new order; a class moved with "Move to..." shows its impact first.
   Manufacturers (Caleb 2026-12-30): the workbook Manufacturer column offers the register as a
   dropdown but accepts any typed make (Excel validation as a warning, not a stop); import adds
   an unknown make to the register as needs review. The Manufacturers screen lists each make
   with its asset count and a Needs review filter, and has two actions on a make: Merge into
   another make (its assets move to the target; "remember this spelling" ticked by default
   saves the name as an alias of the target, unticked overwrites only; the merged make is then
   gone), and Rename (fixes the spelling; the old spelling kept as an alias). Mark reviewed
   clears the flag. Every merge and rename is in the audit log. No manufacturer-to-group links.
4c. Quote Builder (section 8c), from the defect estimates captured since 3b-2. Accept: a quote
   with a needs_inspection defect excludes it; labour lines follow the 8b lookup order.
4d. Setup packages: the definitions layer (class tree, fields, value lists and items, task list
   presets, frequencies, severity scales, sheet templates; never clients, sites, assets, rounds
   or results) exports to a versioned file and imports into a blank or running install, with a
   preview of what is added and what clashes by name; nothing is overwritten unless chosen. A
   fresh install ships almost empty (roles and permissions only); a first-run setup offers
   opt-in packages (predefined value lists, frequencies, any bundled starter packs). The
   subsystems and presets shipped in migrations today move into packages. Accept: export from
   one install and import into a fresh one gives the same definitions; a clash is shown and
   left alone unless chosen; a fresh install has no subsystems until a package is chosen. The first starter pack is "shire building services" (Caleb 2026-12-28): fire
   (AS 1851), emergency lighting (AS/NZS 2293), RCD testing, security and access, air
   conditioning, backflow prevention and thermostatic mixing valves, grounds and
   playgrounds, each with frequencies and task lists; the demo uses it.
4e. Owner view (Caleb 2026-12-28, after 4c): for an asset owner (e.g. a shire) running many
   contractors and its own crews. Site map: each site has latitude and longitude (from the
   address, pin correctable); a map page shows a pin per site coloured by its worst open
   defect priority; a pin opens the site's register filtered by location level, class group
   and defect status; a KML export opens the sites in Google Earth. The map library is bundled
   (no internet scripts); the background imagery source is set per install (open: paid tile
   provider, the owner's own aerial imagery, or none). Works programme report: open defects
   across every contract and subsystem by priority rank, then location, with quoted cost and a
   council decision per defect (approved, deferred, rejected). Quote check: a contractor's
   quoted amount entered against a defect is shown beside the price from that contract's rate
   card (its schedule of rates) and the difference flagged. Invoice check: the invoiced amount
a contractor bills for a round is entered against the round and shown beside the expected
total from its billing lines, with the difference flagged.
5. Packaging (direction, Caleb 2026-12-28: hosted, one instance per customer in an Australian
   data centre, backups and updates run for them; the same Docker Compose install underneath):
   Accept: fresh install from Docker Compose on a clean machine, offline; backup and
   restore as SARA commands (database dump plus stored files), a scheduled nightly backup, and
   restore replaces (never merges) onto the same or a newer version; "load demo" restores a demo
   backup into a separate demo database.

### 13a. Build order rule (Caleb, 2026-12-26)

The goal is a loop where data moves: model -> register -> workbook -> technician -> import ->
register, results and defects -> billing lines -> reports. Stages are ordered to close that loop
thin before any part is made thick.

1. Data before code. Before the next code stage, the field inventory (Caleb's technician-facing
   headers re-expressed as SARA fields: core column, ready-made field, custom-field example or
   derived; pre-filled, technician-entered or both) and a traceability check (every report value
   -> table column -> workbook column or import step -> who fills it) are added to
   docs/design/data-model.md. A report value with no source is a gap to decide, not to build
   around.
2. One end-to-end scenario, in the repo (tests/e2e) and in the grader: a fictional contract,
   a generated round, a script that fills the workbook as a technician would (passes, a fail
   with a defect, a new asset, a removed asset, a corrected field value, an unreported asset),
   import, approval, then the register, results, defects, billing lines and report totals are
   asserted. Steps not built yet are marked expected-to-fail. Every stage turns its steps green
   and may never turn an earlier step red. A stage does not pass on screens alone.
3. Order from here: field inventory and traceability; end-to-end scenario; 3b-1 (model to
   workbook, with the scenario); 3b-2 (import and Return Review); 4 thin (billing lines and the four reports, plain layouts), which closes the
   loop; then 4b (setup screens), polish, and section 16 items.
4. Every brief names the link of the loop it completes and the scenario steps it turns green.
5. Changes to stage order or scope are agreed by Caleb before the brief is written.

## 14. Decisions log

2026-12-24 (Caleb): contractors are the v1 buyer; single-company install hosted by the
contractor; one workbook per maintenance round covering several work orders, returned at the
end of the round; no WO column on the sheet; defect quoting in v1; results per asset;
configurable severity scales from shipped presets; labour class > role > hourly rate with time
bands and contract overrides, including explicit per-band rates; per-asset and fixed lump-sum
billing (lump sums per round, not per visit); named features (section 3, accepted); Help Mode
in v1; allocated workbook copies per technician in v1, shared copies in v1.1, multi-copy data
model from day one; built by a dedicated build agent, Oracle.

2026-12-25 (Caleb): separation of responsibilities - each module owns its code, data and tests,
and a new module (e.g. sales scope -> install handover -> service) is added without touching
workbook generation or import logic (section 11a); automated regression testing (section 11b).

2026-12-25 (Caleb, Stage 1 review): asset refs come from a sequence and are never reused, even
after a demo reset; the demo dump renumbers refs in creation order so golden files stay stable
(DP-S1-a confirmed). Tests are held to the same module boundaries as production code (11a.4-5):
a module's tests use other modules only through their `api.py` and `events.py`.

2026-12-25 (Caleb, Stage 2 review): every template column has an input mode (read-only, free
text, number, date or Value List dropdown); Value Lists are shared across contracts and filed in
Value List Groups, which are folders only; custom columns are in v1, and their values are both
service evidence and the asset's current value in the register.

2026-12-25 (Caleb, end goal): SARA lets a maintenance contractor model any client's assets
without code - the asset hierarchy, the fields each kind of asset carries, the value lists, the
task lists and the work order rules - generates a macro-free Excel round workbook from that
model, imports it back with validation, keeps the register and service evidence, and produces
every report whose required fields the model contains, plus billing and defect quotes. Class
tree of any depth, default two levels; four location levels named per site; manufacturer,
model, serial and barcode are ordinary ready-made fields; every asset has its own barcode and
racks/cabinets are container assets that children name as their parent (5a).

2026-12-25 (Caleb): barcodes are unique per client; the four reports and the billing export of
section 10 stay in v1; SARA suggests parent containers by location, walking up the levels from
the asset's own (5a.4); suggestions are never applied without the coordinator; containers do
not restrict which classes they hold; technicians filter workbook sheets by location (7.6). Reports render as HTML; the v1
reports are fixed, built on registered data sources so a Report Builder module can be added later
without touching other modules (section 16).

2026-12-26 (Caleb): v1 ships one app shell with a left menu built from the module registry and
grouped by job (11c). The shell comes with Stage 3; setup screens leave the Django admin in a
new stage 4b; the admin stays for system administrators only.

2026-12-26 (Caleb, field inventory): each frequency due on a visit is billed separately under
its own work order ("bill each frequency" is the default; "higher frequency supersedes" is an
option); one result per asset per visit covers all frequencies; task lists are per site, copied
from preset lists (starter packs for contractors new to service); task lists are what the
contractor quotes and invoices against; technicians' internal notes and the defect estimates
(material, labour, plant) are recorded per visit and never shown to the customer; every field
has an audience (customer or internal), a required choice when a field is created; client asset
IDs and client classification codes are carried to reports and the billing export; device
passwords are never stored; a "Defects" yes/no column is not needed (reports derive it); several
technicians may service one asset. Field inventory and traceability: docs/design/data-model.md
sections 7 to 9.

- 2026-12-26 (Caleb): 3b-2 scope agreed: thin exception handling (9.6); the Assurance Report
  split moves to stage 4; carry-overs from 3b-1 grading (a test per protected link, database
  refusals for a class or manufacturer renamed to an alias and for a rule scope link off-site).

- 2026-12-27 (Caleb): stage 3b-3 (field realities, 9.7) before stage 4. Send back gives the
  technician his own file annotated (not a separate list). Stage 4 decisions: Quote Builder moves
  to stage 4c; PDF output is the browser's print to PDF from a print stylesheet until stage 5
  (no new package); an unpriced result is not a review exception (Caleb
  2027-01-01): approval writes lines for priced links only; the Billing Report lists links with no rate
  and `Price again` bills them once rates exist, never twice.

- 2027-01-01 (Caleb): in a round with several frequencies, a frequency with no work order rule for an
  asset is not due for that asset (no exception); the exception stays only when no frequency has a rule,
  and when two rules clash.

- 2026-12-27 (Caleb): add beside the list (11c.9) is a platform rule for stage 4b, across every
  setup and contract screen; no admin stopgap before then.

- 2026-12-27 (Caleb): 11c.9 gains edit in place and drag to reorder for stage 4b; moving to
  another parent is an explicit action, never a drag; no admin stopgaps before 4b. New stage 4d
  setup packages (starter packs move up from section 16); a fresh install is almost empty with
  opt-in packages; backup, restore and load demo in stage 5; the product demo is a restored
  backup of an install Caleb builds himself. Open for the 4d brief: whether the standard
  frequencies are pre-ticked.
- Stage 4 (Caleb 2026-12-28): a Fail row needs description, severity and either labour required
  or Needs inspection = Yes (new workbook column); material and plant stay optional. Per-asset
  billing lines are written when each return is approved, lump sums once when the round is
  approved; billing lines and the export are as priced (no tax), the Billing Report shows GST
  from the contract setting; Assurance per period across rounds moves to 4b; no backfill of
  billing for returns approved before stage 4.
- Owners as buyers (Caleb 2026-12-28): SARA is also for asset owners such as shires. Sites
  belong to the client (stage 4a2, before 4b), severity levels get a common priority rank,
  and the owner view (site map, works programme, quote check against the schedule of rates)
  is stage 4e after 4c.
- Shire-first (Caleb 2026-12-28): spec 1 leads with small shires and local government with
  contractor-led building maintenance; contractors and secure sites are second fits. 4e adds
  the invoice check; 4d's first starter pack is shire building services; stage 5 is hosted
  per customer in Australia. Not taken: schools as a tier, a register spreadsheet import, a
  pilot price for the first shire.
- 2026-12-30 (Caleb): manufacturer is a lenient register. Subsystem and asset class carry what
  defects and quotes need; make is for the owner (replacement, recalls, obsolescence) and needs
  only consistent spelling. Imports add unknown makes as needs review instead of raising an
  exception; the admin merges (alias or overwrite) and renames in 4b's Manufacturers screen. Not
  taken: manufacturer lists per class group; plain free text.
- 2026-12-31 (Caleb): stage 4a3 (customer report templates) goes before 4b, so SARA can fill a
  customer's own handover, register, defect and invoice templates. Fill the customer's file
  rather than build columns from scratch: the output then is their document. An asset new in a
  round maps to the customer's plain "operating" word unless their template's instructions say
  otherwise.
- 2026-12-31 (Caleb): register spreadsheet import is taken after all (stage 4a4), reversing the
  "not taken" above: contractors winning a site get its register as a spreadsheet and rebuild
  it by hand today. Condition is the industry 1 to 5 scale (1 best); customers' own words are
  template value maps. Stage 4a5 imports completed rounds from existing workbooks and rate cards
  keyed by SOR code; rate variants stay optional (many customers price by class and frequency
  only).

## 15. Open questions

None open.

## 16. Later (not v1)

- Shared workbook copies (v1.1, section 7).
- Edit mode (personalise screens): users or an administrator reorder and hide panels and
  fields on record screens, per user or as a company layout; required panels and fields cannot
  be hidden; new releases slot new fields into saved layouts. Scope decided after Stage 4.
  Dark theme.
- Report Builder module: user-defined reports over the registered data sources (section 10).
- Handover module: sold install scope -> service assets and work order rules (11a).
- Area serviced: an optional link from a device to the location it covers when that differs
  from where it sits.
