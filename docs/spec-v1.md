# SARA v1 specification (draft)

Servicing Assurance and Revenue Analytics.
Status: DRAFT for Caleb's review. Source material: Caleb's spoken requirements (2026-12-24) and
public maintenance-standard conventions only. No customer data, files or code from any employer.

## 1. Product

SARA lets a maintenance contractor define a service contract once, generate an offline Excel
technician workbook for each maintenance round at a site, import the completed workbook when
the round is finished, and get out of it an asset register, servicing assurance evidence,
priced defect quotes and billing.

A maintenance round is one scheduled maintenance of a site (e.g. the 2027 first-half 6-monthly
service). It can take many site visits over days or weeks; the workbook travels with the
technicians for the whole round and comes back to SARA once, at the end.

Built for sites where technicians may carry an approved laptop but not phones or tablets
(defence, corrections, other secure sites), and for contractors whose ERP must stay as it is.

Buyer: the maintenance contractor (service / operations manager).

## 2. Users and roles

1. Admin: users, system settings, asset class library, field catalogue.
2. Coordinator: contracts, sites, locations, work orders, rates, sheet templates; generates
   workbooks; imports and approves; raises and issues quotes.
3. Viewer: read-only, runs reports.
4. Technician: no account. Only ever handles the generated Excel workbook.

Every create/change/approve is written to an audit log (who, when, before, after).

## 3. Features (named) and scope

Each feature has a product name used in the UI, the user guide (section 12) and sales material.

1. Contract Builder: clients, contracts, sites, locations (section 5).
2. Class Library: subsystems, asset classes, task lists per frequency.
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
- Site: contract, name, code, address, access notes.
- Location: site, building, level, area. Three fixed levels in v1; level and area may be blank.
  Unique per (site, building, level, area).
- Subsystem: name (e.g. Intruder Detection, Access Control, CCTV, Intercom, Fire). Global list.
- AssetClass: subsystem, name, aliases (for import matching), requires_barcode Y/N,
  billable Y/N, rate_variant_required Y/N.
- Frequency: code and months (1M, 3M, 6M, 12M, 60M...). Global list.
- TaskList: asset class + frequency -> ordered tasks (text). One per pair.
- WorkOrderRule: contract, site, subsystem, frequency, optional location scope (a list of
  buildings, or building + level), client WO number, contractor WO number, valid from/to,
  billable Y/N, billing mode (per_asset | fixed_per_round), fixed amount (fixed mode only).
- Round: site, period label (e.g. "2027-H1"), frequencies due, planned start/end, status
  (planned, issued, returned, approved, closed), workbook versions issued.
- Asset: site, location, asset class, description, manufacturer, model, serial, barcode,
  rate variant, status (active, removed, replaced), replaced_by, system asset ref (SARA-issued,
  never reused).
- WorkbookCopy: round, copy number, assigned technician(s), allocation (subsystems, buildings or
  asset list), version, status (issued, returned, imported, void).
- CopyAsset: workbook copy, asset. In v1 an asset belongs to at most one live copy per round.
- Return: workbook copy, uploaded file, uploaded by/at, status (staged, approved, rejected).
- RoundResult: round, asset, source return, derived work order rule, frequency applied, result,
  condition, notes, tech initials, date serviced. One per asset per round.
- Defect: asset (or location if asset unknown), round, description, severity (a level from the
  contract's scale), status (open, quoted, approved, rectified, closed), needs_inspection Y/N.
- SeverityScale, SeverityLevel: 8a.
- LabourClass, LabourRole, WorkType, ContractLabourRate: 8b.
- RateLine: contract, kind (service | remedial), asset class, frequency (service only),
  variant (blank or text), unit price, description.
- Quote, QuoteLine: 8c.
- SheetTemplate, TemplateField: section 7.
- Manufacturer: name, aliases. Picked from a list; aliases catch variant spellings on import.
- Technician: initials, name. Global list (no login).
- HelpTopic: section 12.

## 6. Work Order Rules (no WO on the sheet)

The technician never sees or picks a work order. For each RoundResult, SARA derives it:

1. Candidate rules: same site, the asset class's subsystem, a frequency due in this round,
   valid on the service date.
2. If a rule has a location scope, it matches only assets inside that scope.
3. Exactly one rule must match. Overlapping rules are refused when the coordinator saves them
   (same site + subsystem + frequency with intersecting scope and dates).
4. When several frequencies fall due in one round (e.g. 6M and 12M), the asset is serviced and
   billed once, under the highest-frequency task list due (12M covers 6M). Configurable per
   contract: "higher frequency supersedes" (default) or "bill each frequency".
5. No match, or a non-billable rule: the row is still recorded and goes to the exceptions list.
   SARA never guesses.

## 7. Sheet Designer and Round Generator

Field catalogue (fixed keys; templates can rename labels, reorder, hide, mark required, but can
never add keys): building, level, area, subsystem, asset_class, description, manufacturer,
model, serial, barcode, rate_variant, result, condition, defect_description, defect_severity,
notes, tech_initials, date_serviced.

Hidden on every row: asset_ref (blank for new rows), row checksum.

A Round is issued as one or more workbook copies. Generated with openpyxl, no macros, opens on
a locked-down laptop. Several technicians and several days can work in a copy; tech_initials and
date_serviced are per row.

Allocated copies (v1): the coordinator splits the round's assets between copies by subsystem,
building, or a picked asset list; each asset is in exactly one copy; each copy is stamped with
its technician(s). A single-tech round is a round with one copy. Each copy is returned and
imported on its own (section 9). Shared copies (every tech gets the whole round, overlaps
resolved on import) are v1.1; the data model supports them from day one.

1. Sheet per subsystem, pre-filled with the site's active assets of that subsystem, sorted by
   location, plus a block of blank rows for new finds.
2. Dropdowns (data validation from a hidden Lists sheet): building, level, area (dependent on
   building via named ranges), asset_class (filtered to the sheet's subsystem), manufacturer,
   result, condition, severity, tech_initials.
3. Result values: Pass, Fail - defect raised, Not tested - no access, Not tested - other,
   Removed, New asset.
4. Tasks tab: the task list for each asset class and frequency due, for the technician to read.
5. Help tab: a one-page technician guide (how to fill in rows, add new assets, raise defects).
6. Protection: header and key columns locked; only input cells editable; sheets can't be added
   or renamed.
7. Hidden Meta sheet: round id, copy number, workbook version, template version, generated
   timestamp, checksum. A re-generated workbook supersedes older versions; importing an old version is
   refused.

Results are recorded per asset. Failed tasks are described in the defect text.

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
- SeverityScale: name, source preset (if copied). SeverityLevel: scale, order, name,
  description, target response (hours, optional), colour.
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

1. Coordinator selects open defects (by site, round or subsystem) and builds a quote. Each line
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
   location exists (or flagged new location), barcode rules, manufacturer alias resolution,
   duplicate barcodes (allowed on contents of a cabinet, flagged otherwise).
3. Diff shown before anything is written: new assets, changed attributes, removals, results,
   defects, exceptions (unmatched WO rule, unpriced, invalid rows, assets not reported).
4. Coordinator fixes or accepts each exception, then approves. On approval: new assets get a
   system asset ref; RoundResults and Defects are created; asset history updated.
5. A row deleted by the technician means "not reported", never "removed". Removal only via the
   Removed result.

## 10. Reports

1. Asset Register report: by site/location/subsystem, with status and last serviced date.
2. Assurance Report: per round and per period, assets due vs serviced vs not tested (with
   reason) vs not reported, coverage % per site and subsystem; can be grouped by attendance date
   and technician initials.
3. Defect Report: open defects by severity and location; quote status.
4. Billing Report: per round, per work order, priced lines and lump sums with totals;
   exceptions listed separately.
5. Billing Export: CSV of billing lines for ERP import (contract no., client WO, contractor WO,
   asset ref, class, frequency, qty, unit price, total; lump sums as one line per rule).

All reports export to Excel and PDF.

## 11. Platform and non-functional

- Django + Postgres + openpyxl; server-rendered UI (Django admin for setup screens in early
  stages, purpose-built screens for generate/import/approve/reports).
- Packaged as Docker Compose; one company per install, hosted by the contractor on their own
  server or cloud tenancy. Runs with no internet access; no telemetry.
- Backups: documented Postgres dump/restore; workbooks stored with each round.
- Demo data: a generator for fictional clients, sites and assets. No real data in the repo.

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

1. Skeleton: models, admin setup screens, demo generator, help framework, tests. Accept: a
   fictional client with 2 sites, 3 subsystems, classes, task lists, rates and WO rules set up
   without code; Help Mode opens the right guide section on at least one screen.
2. Round Generator: Accept: a workbook for a round with 2 frequencies due opens in Excel with
   all dropdowns and protection working, no macro warnings.
3. Return Review: Accept: round trip of a filled workbook with new, changed, removed, deleted
   and invalid rows gives the correct diff, and approval updates the register; a round issued
   as two allocated copies imports each copy separately, and the Assurance Report splits by
   date and initials.
4. Rate Card, Labour Card, Quote Builder, reports: Accept: Billing Report totals (per-asset and
   lump sum) match a hand calculation on demo data; unpriced items show as exceptions; a quote
   with a needs_inspection defect excludes it; labour lines follow the 8b lookup order.
5. Packaging: Accept: fresh install from Docker Compose on a clean machine, offline.

## 14. Decisions log

2026-12-24 (Caleb): contractors are the v1 buyer; single-company install hosted by the
contractor; one workbook per maintenance round covering several work orders, returned at the
end of the round; no WO column on the sheet; defect quoting in v1; results per asset;
configurable severity scales from shipped presets; labour class > role > hourly rate with time
bands and contract overrides, including explicit per-band rates; per-asset and fixed lump-sum
billing (lump sums per round, not per visit); named features (section 3, accepted); Help Mode
in v1; allocated workbook copies per technician in v1, shared copies in v1.1, multi-copy data
model from day one; built by a dedicated build agent, Oracle.

## 15. Open questions

None open.
