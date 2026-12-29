# SARA data model and data flow

Status: generated 2026-12-26 from the live schema of main + stage-3a-shell (e587f60), checked
against spec sections 5, 5a, 8, 9 and 10. Part 1 is what exists. Part 3 is PROPOSED and not built.
Where this file and the spec disagree, the spec wins until the spec is changed.

Database: PostgreSQL. Every table is named `<module>_<model>` (for example `core_asset`,
`rounds_workbookcopy`). Every table has `id bigint` primary key (auto), `created_at` and
`updated_at`. Foreign key columns end in `_id`. Delete rules are shown as [CASCADE], [PROTECT]
(delete refused while referenced) or [SET NULL].

## 1. Tables that exist

### 1.1 Setup (global, built once per company)

| Table | Columns | Keys and constraints |
|---|---|---|
| core_classgroup | name, order | parent_id -> core_classgroup [PROTECT], null = top level (subsystem). Unique name per parent |
| core_assetclass | name, aliases (json), requires_barcode, container, billable, rate_variant_required | group_id -> core_classgroup [PROTECT]. Unique (group, name) |
| core_field | key (unique), label, type, role, unique, active, order, help_text | value_list_id -> core_valuelist [PROTECT], null. M2M applies_to_groups -> core_classgroup, applies_to_classes -> core_assetclass. One active field per role |
| core_valuelistgroup | name (unique), order | |
| core_valuelist | key (unique), name, active | group_id -> core_valuelistgroup [PROTECT] |
| core_valuelistitem | value, order, retired_at | value_list_id -> core_valuelist [CASCADE]. Unique (list, value) |
| core_frequency | code (unique), months | |
| class_library_tasklist | tasks (json, ordered) | asset_class_id -> core_assetclass [CASCADE], frequency_id -> core_frequency [PROTECT]. Unique (class, frequency) |
| core_manufacturer | name (unique), aliases (json) | |
| core_severityscale | name, is_preset | contract_id -> core_contract [CASCADE], null = preset. source_preset_id -> core_severityscale [SET NULL] |
| core_severitylevel | rank, name, description, target_response_hours, colour | scale_id -> core_severityscale [CASCADE]. Unique (scale, rank). rank 1 (most urgent) to 5, check constraint severity_rank_1_to_5; at most 5 levels per scale |
| core_technician | initials (unique), name | |
| pricing_labourclass | name (unique) | |
| pricing_labourrole | name, default_rate, min_charge_hours, cost_rate | labour_class_id -> pricing_labourclass [CASCADE]. Unique (class, name) |
| pricing_worktype | name (unique), multiplier | |

### 1.2 Contracts (one customer)

| Table | Columns | Keys and constraints |
|---|---|---|
| core_client | name, code (unique), notes | |
| core_contract | name, number, start_date, end_date, status, parts_markup_pct, gst_setting, multi_frequency_rule, require_client_ref | client_id -> core_client [CASCADE] |
| core_site | name, code, address, access_notes, level1_name..level4_name | client_id -> core_client [PROTECT]. Unique (client, code) (4a2) |
| core_location | level1..level4 | site_id -> core_site [CASCADE]. Unique (site, level1-4) |
| core_asset | asset_ref (unique), values (json: the user-defined fields), rate_variant, status | site_id -> core_site [CASCADE], location_id -> core_location [PROTECT], asset_class_id -> core_assetclass [PROTECT], parent_id -> core_asset [SET NULL] (container), replaced_by_id -> core_asset [SET NULL] |
| work_order_rules_workorderrule | scope_level1 (json), scope_level2, client_wo, contractor_wo, valid_from, valid_to, billable, billing_mode, fixed_amount | contract_id -> core_contract [CASCADE], site_id -> core_site [CASCADE], class_group_id -> core_classgroup [PROTECT], frequency_id -> core_frequency [PROTECT] |
| rounds_sheettemplate | name, version, active | contract_id -> core_contract [CASCADE]. One active template per contract |
| rounds_templatefield | key, label, order, hidden, required, read_only | template_id -> rounds_sheettemplate [CASCADE]. Unique (template, key). `key` names a core column or a core_field.key (text, not a foreign key) |
| pricing_rateline | kind (service/remedial), variant, unit_price, description | contract_id -> core_contract [CASCADE], asset_class_id -> core_assetclass [PROTECT], frequency_id -> core_frequency [PROTECT], null for remedial. Unique (contract, kind, class, frequency, variant) |
| pricing_contractlabourrate | explicit_rate, rate_override | contract_id -> core_contract [CASCADE], role_id -> pricing_labourrole [CASCADE], work_type_id -> pricing_worktype [CASCADE], null. Unique (contract, role, work type) |

### 1.3 Rounds, returns, defects, quotes

| Table | Columns | Keys and constraints |
|---|---|---|
| core_round | period_label, planned_start, planned_end, status | site_id -> core_site [CASCADE], contract_id -> core_contract [PROTECT] (4a2; the contract's client is the site's client, checked in clean). M2M frequencies -> core_frequency |
| rounds_workbookcopy | copy_number, allocation (json), version, status, file, checksum, generated_at | round_id -> core_round [CASCADE]. M2M technicians -> core_technician. Unique (round, copy_number) |
| rounds_copyasset | | copy_id -> rounds_workbookcopy [CASCADE], asset_id -> core_asset [CASCADE]. Unique (copy, asset) |
| returns_return | file, uploaded_at, status | copy_id -> rounds_workbookcopy [CASCADE], uploaded_by_id -> auth_user [SET NULL] |
| returns_roundresult | result, values (json, as returned: the service evidence), tech_initials, date_serviced | round_id -> core_round [CASCADE], asset_id -> core_asset [CASCADE], source_return_id -> returns_return [CASCADE], work_order_rule_id -> work_order_rules_workorderrule [SET NULL], frequency_id -> core_frequency [PROTECT]. Unique (round, asset) |
| core_defect | description, status, needs_inspection | asset_id -> core_asset [SET NULL], location_id -> core_location [SET NULL], round_id -> core_round [SET NULL], severity_id -> core_severitylevel [PROTECT] |
| quotes_quote | number, status, client_ref, issued_on | contract_id -> core_contract [CASCADE]. Unique (contract, number) |
| quotes_quoteline | kind, hours, qty, description, unit_price | quote_id -> quotes_quote [CASCADE], defect_id -> core_defect [SET NULL], rate_line_id -> pricing_rateline [SET NULL], labour_role_id -> pricing_labourrole [SET NULL], work_type_id -> pricing_worktype [SET NULL] |

### 1.4 System

| Table | Columns | Keys and constraints |
|---|---|---|
| core_auditentry | at, action, model, object_id (text), before (json), after (json) | user_id -> auth_user [SET NULL]. object_id is not a foreign key, so history survives deletes |
| core_userprofile | help_mode, text_size, density | user_id -> auth_user [CASCADE] |
| core_gridpreference | screen_key, columns (json) | user_id -> auth_user [CASCADE]. Unique (user, screen_key) |
| core_helptopic | key (unique), page, anchor, title | |
| auth_user, auth_group, ... | Django's own | |

## 2. Diagram

```mermaid
erDiagram
  core_client ||--o{ core_contract : has
  core_client ||--o{ core_site : owns
  core_contract ||--o{ core_round : rounds
  core_site ||--o{ core_location : has
  core_site ||--o{ core_asset : holds
  core_location ||--o{ core_asset : "located at"
  core_assetclass ||--o{ core_asset : "is a"
  core_asset |o--o{ core_asset : "parent (container)"
  core_classgroup |o--o{ core_classgroup : parent
  core_classgroup ||--o{ core_assetclass : groups
  core_valuelistgroup ||--o{ core_valuelist : folders
  core_valuelist ||--o{ core_valuelistitem : items
  core_valuelist |o--o{ core_field : "list type"
  core_field }o--o{ core_classgroup : "applies to"
  core_field }o--o{ core_assetclass : "applies to"
  core_assetclass ||--o{ class_library_tasklist : tasks
  core_frequency ||--o{ class_library_tasklist : at
  core_contract ||--o{ work_order_rules_workorderrule : rules
  core_site ||--o{ work_order_rules_workorderrule : at
  core_classgroup ||--o{ work_order_rules_workorderrule : covers
  core_frequency ||--o{ work_order_rules_workorderrule : at
  core_contract ||--o{ rounds_sheettemplate : templates
  rounds_sheettemplate ||--o{ rounds_templatefield : columns
  core_contract ||--o{ pricing_rateline : prices
  core_assetclass ||--o{ pricing_rateline : priced
  pricing_labourclass ||--o{ pricing_labourrole : roles
  core_contract ||--o{ pricing_contractlabourrate : rates
  pricing_labourrole ||--o{ pricing_contractlabourrate : for
  pricing_worktype |o--o{ pricing_contractlabourrate : for
  core_contract |o--o{ core_severityscale : uses
  core_severityscale ||--o{ core_severitylevel : levels
  core_site ||--o{ core_round : rounds
  core_round }o--o{ core_frequency : due
  core_round ||--o{ rounds_workbookcopy : copies
  rounds_workbookcopy }o--o{ core_technician : "issued to"
  rounds_workbookcopy ||--o{ rounds_copyasset : lists
  core_asset ||--o{ rounds_copyasset : "on copy"
  rounds_workbookcopy ||--o{ returns_return : returned
  returns_return ||--o{ returns_roundresult : evidence
  core_round ||--o{ returns_roundresult : results
  core_asset ||--o{ returns_roundresult : serviced
  work_order_rules_workorderrule |o--o{ returns_roundresult : "billed under"
  core_asset |o--o{ core_defect : defects
  core_round |o--o{ core_defect : "found on"
  core_severitylevel ||--o{ core_defect : severity
  core_contract ||--o{ quotes_quote : quotes
  quotes_quote ||--o{ quotes_quoteline : lines
  core_defect |o--o{ quotes_quoteline : quoted
  pricing_rateline |o--o{ quotes_quoteline : priced
```

## 3. Data flow through one round

1. Setup (once): class tree, classes, fields and value lists, frequencies, task lists,
   technicians, labour catalogue. Writes the 1.1 tables.
2. Contract: client, contract, sites with their level names, locations, assets, work order
   rules, sheet template, rate lines, labour rates, severity scale. Writes the 1.2 tables.
3. Plan: a core_round for a site and period, with the frequencies due.
4. Allocate: rounds_workbookcopy rows (who, which share) and rounds_copyasset (which assets).
5. Generate: reads asset, location, class, field, value list, task list and template; writes the
   .xlsx file, version and checksum on the copy. Status issued.
6. Technician works the sheet offline in Excel.
7. Upload (3b): returns_return, status staged. Meta sheet checked against copy, version, checksum.
8. Validate and diff (3b): each row checked against the model; differences and exceptions shown.
   Nothing touches the register yet. (Proposed tables, 4.1.)
9. Approve (3b): new assets get asset_ref; core_asset values updated; returns_roundresult
   written (one per asset per round, values as returned); core_defect written; audit entries.
10. Price (4): each result matched to a work order rule (contract, site, class group under the
    asset's class, frequency, location scope, date) and a rate line. Unmatched or unpriced rows
    become exceptions.
11. Quote: quotes_quote and quotes_quoteline from defects, rate lines and labour rates.
12. Report: register, assurance, defect and billing reads; billing export CSV.

## 4. Proposed (not built)

4.1 Import staging (Stage 3b; spec 9.2 says "a staging record"):
- returns_returnrow: return_id -> returns_return [CASCADE], row_number, asset_id -> core_asset
  [SET NULL] (null for a new asset), raw (json, the row as read), parsed (json), outcome
  (match/new/changed/removed/not reported).
- returns_exception: return_id [CASCADE], row_id -> returns_returnrow [CASCADE], null for
  return-level problems, kind, field_key, message, resolution (open/fixed/accepted), resolved_by
  -> auth_user [SET NULL], resolved_at.

4.2 Billing (Stage 4): a frozen billing line, written when a return or round is approved.
- billing_billingline: kind (asset | lump_sum), round_id -> core_round [PROTECT], result_id ->
  returns_roundresult [PROTECT], null for a lump sum, frequency_id -> core_frequency [PROTECT],
  work_order_rule_id [PROTECT], rate_line_id [SET NULL] (null for a lump sum), contract_number,
  client_wo, contractor_wo, asset_ref, class_name, client_group_code, client_class_code,
  client_asset_id, frequency_code, rate_variant, qty, unit_price, total, exported_at.
  Unique (result, frequency) for asset lines; unique (round, work_order_rule) for lump sums.
  A trigger refuses any UPDATE except exported_at and rate_line_id becoming NULL.
  The texts and prices are copies taken at approval time, so a later price or name change
  never rewrites what was billed. Billing Report and Billing Export read this table.

4.2a Exception providers (Stage 4, brief 3.1): no table. A module adds checks to Return Review
without Returns importing it, by listing entries in `sara_module["exception_providers"]`
(core/registry.py documents the same interface):
- Entry: `{"kind": "unpriced", "actions": ["accept", "skip_row"], "check":
  "sara.modules.pricing.exceptions.unpriced"}`. `kind` is merged into Return Review's KINDS (kind to
  allowed actions) and RANK (display order, after the built-in kinds, in registry order) at first use,
  never at import. A provider kind is not routine (it never joins ROUTINE_KINDS).
- `check` is a dotted path resolved with `import_string` at first use. Return Review calls it once for
  each evaluated Pass or Fail row that has work orders: `check(row) -> [{"kind", "message",
  "column"}]`. `message` has no "{sheet} row {n}: " prefix (Return Review adds it); `column` is the
  row-1 key of the cell concerned, or "" for the whole row. An empty list means the row is fine.
- `row` is `{"contract_id", "class_id", "rate_variant", "work_orders": [{"frequency_id",
  "frequency_code", "rule_id", "billable", "billing_mode"}]}`. `rate_variant` is the variant that will
  apply: the row's own when given, else the asset's. `billing_mode` is per_asset or fixed_per_round.
- A check only reads. Findings are stored as returns_exception rows (4.1) like any other kind.
- Today one provider exists: pricing's `unpriced` (a billable per-asset work order with no service
  rate for its contract, class, frequency and variant).

4.3 Reports: no table. Each report declares the data sources and field keys or roles it needs
(spec 10, 11a.7); a report is offered when every required field exists in the model.

## 5. Findings to decide

1. Delete cascades reach service evidence. Deleting a client cascades to contracts, sites, assets,
   rounds, returns and round results. Deleting an asset deletes its round results.
   AGREED (Caleb, 2026-12-26), goes into the Stage 3b brief:
   PROTECT on the evidence chain (site -> asset, asset -> roundresult, round -> roundresult,
   return -> roundresult, client -> site, contract -> round, client -> contract). Clients and contracts get an
   inactive status instead of being deleted.
2. Custom field values live in one jsonb column (core_asset.values, returns_roundresult.values),
   keyed by core_field.key. Good for "any client's model without code" and for history; the
   database cannot enforce the field's type, list or uniqueness, so the app does (5a.3). Barcode
   uniqueness per client is therefore app-enforced. Keep jsonb, and add an index per unique field
   when reporting needs it.
3. core_asset has both site_id and location_id, and location already has a site. Same for
   work_order_rule (contract_id and site_id). Nothing stops them disagreeing.
   AGREED (Caleb, 2026-12-26), goes into the Stage 3b brief: a database check or drop the
   redundant column.
4. rounds_templatefield.key and the keys inside values json refer to core_field.key by text.
   Renaming a field key would orphan them. Proposal: field keys are immutable once used.

## 6. Querying and datafixes

Connect with psql or any PostgreSQL client (DBeaver, pgAdmin) using the DATABASE_URL of the
install. Read examples:

```sql
-- assets on a site with their barcode and serial
select a.asset_ref, c.name as class, l.level1, l.level2,
       a.values->>'barcode' as barcode, a.values->>'serial' as serial
from core_asset a
join core_site s on s.id = a.site_id
join core_assetclass c on c.id = a.asset_class_id
join core_location l on l.id = a.location_id
where s.code = 'DEMO-S1' and a.status = 'active';

-- correct one asset's serial
begin;
update core_asset set values = jsonb_set(values, '{serial}', '"SN-12345"'), updated_at = now()
where asset_ref = 'A000123';
-- check, then commit; or rollback;
```

Rules for datafixes:
1. Raw SQL bypasses the audit log: core_auditentry is written by Django save/delete signals
   (sara/core/audit.py), so SQL and queryset.update() leave no trace. Either load and .save()
   the object in `manage.py shell` (audited), or insert a core_auditentry row in the same
   transaction.
2. Always begin / check / commit. Take a pg_dump first on a live install.
3. Never edit asset_ref, field keys or anything under the evidence chain (returns_roundresult)
   without a written reason in the audit entry.
4. Value list items are retired (retired_at), never deleted.

## 7. Field inventory (agreed by Caleb 2026-12-26; in the spec: 5, 5a.3, 5a.5, 6, 7, 8c, 10, 14, 16)

Kinds: CORE (SARA owns it; automation depends on it; always on the workbook), READY (shipped in
the default field library; can be hidden or relabelled), PACK (an industry starter-pack field:
an ordinary user-defined field, restricted to the subsystems or classes it applies to), DERIVED
(SARA calculates it; read-only), LATER. Direction: pre-filled from the register, tech enters, or
both (pre-filled and corrected on site; import diff).

### 7.1 Register and location
1. Location levels 1-4 (site names them, e.g. Building, Floor, Area/Wing, Room). CORE. Both: a
   new location from site is an import flag.
2. Subsystem. CORE (top-level class group). Pre-filled; tech picks for a new asset.
3. Asset class. CORE. Pre-filled; tech picks for a new asset. "Other" is accepted on import only
   as an exception the coordinator resolves to a real class: an "Other" asset has no task list,
   no rate line and no client code, so it can be neither serviced to a plan nor billed.
4. Asset ref. CORE, SARA-issued, never reused.
5. Full location description. DERIVED: site code + levels joined with "/".
6. Description, manufacturer, model, barcode, serial number. READY (exist).
7. Condition rating. READY (exists; list). Tech enters each visit: stored on the result as
   evidence and as the register's current value.
8. Date of install (if known). READY, new, date. Both. Feeds asset-age reporting later.
9. Client asset ID (the client's own CMMS id). READY, new. Pre-filled, read-only on the sheet.
10. Client classification codes (the client's code for each subsystem and asset class).
    DERIVED from a new table: client_id + class_group_id or asset_class_id -> code, unique per
    client. Shown read-only on the sheet; carried on the billing export.
11. IP / system ID, MAC address. PACK (electronic security).
12. VMS matrix number. PACK, applies to CCTV cameras only.
13. Service tag (warranty and parts id on head-end units: servers, NVRs). PACK, applies to
    head-end classes only.
14. Device login details. NOT STORED. At most a text reference to where the credentials are
    held; passwords never go into the register or onto a workbook.
15. Area serviced (a device that covers an area other than where it sits). LATER: an optional
    "serves location" link to core_location, for "what covers area X" reports.

### 7.2 Per visit (the service result)
1. Work order(s). DERIVED at import from work order rules, one per frequency due. Not on the
   sheet (decision 2026-12-24: the technician never picks a WO); shown in Return Review, billing
   and reports. Rules are per site, per subsystem (class group), per frequency.
2. Result. CORE. Replaces a yes/no "job plan carried out": Pass, Fail - defect raised, Not tested
   - no access, Not tested - other, Removed, New asset. One result per asset per visit covers
   every frequency due on that visit.
3. Technician initials. CORE. Several technicians per asset (e.g. "SP/CH"): stored as text as
   written, plus a link to each core_technician resolved at import.
4. Date serviced. CORE.
5. Tech notes. CORE, new, per visit, INTERNAL: notes for the quoter or supervisor; never shown on
   customer-facing reports. Today's ready-made "notes" register field is the wrong home (it is a
   permanent asset attribute).
6. "Defects" yes/no. DROPPED: it is the inverse of the result; reports derive it.

### 7.3 Defect (customer-facing text plus the quote inputs)
1. Defect description. CORE, customer-facing.
2. Severity. CORE (contract's scale).
3. Material required, labour required, plant/equipment required. CORE, new, tech enters,
   INTERNAL. The tech's on-site estimate; the Quote Builder starts a quote from them.

### 7.4 Field audience
Fields gain an audience: customer (default) or internal. Customer-facing reports and exports leave
internal fields out. Applies to user-defined fields too.

## 8. Model changes the inventory implies (agreed 2026-12-26)

1. Billing per frequency. Each frequency due on a visit is invoiced separately under its own work
   order. Contract default changes to "bill each frequency"; "higher frequency supersedes" stays
   as an option. returns_roundresult stays one per asset per visit (the evidence) and gains
   frequencies serviced (M2M core_frequency); its single work_order_rule_id and frequency_id go.
   billing_billingline (4.2) becomes one row per result per matched rule. The Tasks sheet shows
   every frequency due in bill-each mode (it already does).
2. Task lists: scope preset or site. Presets form a library (starter packs); a site gets copies
   it can edit; source_preset_id keeps the link (same pattern as severity scales).
   class_library_tasklist gains site_id -> core_site (null = preset) and source_preset_id; unique
   (site, class, frequency). Audience on core_field is a required choice when a field is created.
3. Starter packs (LATER): a bundle of classes, PACK fields, value lists, preset task lists and
   default frequencies for one industry, loaded into a new install.
4. New: core_clientclasscode (client_id, class_group_id or asset_class_id, code).
5. New defect columns: material_required, labour_required, plant_required (text).
6. New result columns: tech_notes (text, internal); technicians (M2M core_technician).
7. core_field gains audience (customer | internal).

## 9. Traceability: every report value to its source

1. Asset Register: site, location levels (core_location), subsystem and class (core_classgroup,
   core_assetclass), status, every customer-audience field (core_asset.values), last serviced
   date = latest returns_roundresult.date_serviced, client asset ID and client codes (7.1),
   work order(s) per frequency (work_order_rules_workorderrule.client_wo matched to the asset).
   Source of every value: the register, maintained by import approval.
2. Assurance: assets due = assets of the site matched by a work order rule for a frequency in the
   round; serviced = result Pass or Fail; not tested with reason = the two Not tested results;
   not reported = due with no result; coverage % by site and subsystem; grouping by date serviced
   and technician (7.2.3 link). Every value is written by import approval.
3. Defect: core_defect description, severity, status, location; quote status from
   quotes_quoteline.defect -> quotes_quote.status. Internal estimate fields excluded.
4. Billing Report and Billing Export: billing_billingline (contract number, client WO,
   contractor WO, asset ref, class, client codes, frequency, qty, unit price, total); lump sums
   one line per fixed-price rule; unmatched or unpriced results listed as exceptions. Written at
   approval from result + work order rule + rate line.
5. Quote: defect (description, severity, asset, location) + the tech's material, labour and plant
   estimates + labour card lookup (8b) + rate lines.
Gaps found: none left once 7 and 8 are accepted; 7.1.15 (area serviced) is reported only after
it is built.
