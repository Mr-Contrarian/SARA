# Stage 4 brief (thin): billing lines and the four reports

Read first, in full: spec (`docs/spec-v1.md`) sections 5, 5a, 6, 8, 9, 10, 11, 11a, 11b, 11c, 13,
13a, 14; `docs/design/data-model.md` sections 3, 4.2, 4.3, 8, 9; `docs/briefs/stage-3b2.md` and
`docs/briefs/stage-3b3.md` (both with their clarifications); this brief. Where this brief and the
spec differ, this brief wins for this stage; say so in your report.

## 0. The loop link and the scenario steps (spec 13a rule 4)

Link: import approval -> billing lines -> reports. This closes the loop: a round goes out as a
workbook, comes back, is approved, is billed, and is reported. Steps 7 and 8 of
`tests/e2e/test_round_trip.py` turn green; steps 1 to 6 stay green.

Build in this order, committing after each: section 1 (defect completeness carry-over), 2
(billing module and events), 3 (unpriced exception), 4 (billing lines at approval), 5 (scenario
step 7), 6 (reports and the billing export), 7 (scenario step 8), 8 (screens and menu), 9
(guide), 10 (tests still missing).

Placement: branch `stage-4-billing` from main at the commit that adds this brief. Never commit
to main, never push. Commit messages `stage 4: <section> - <what>`. No new packages. Record each
choice the brief leaves open on the stage page `projects/sara/stage-4` in the same commit, not at
the end. Tests run in parallel (`make check` uses `-n auto`); keep every new test independent of
order and of other test files.

Out of scope (do not build): Quote Builder and quote status (stage 4c); labour card lookups;
Assurance Report per period across rounds (stage 4b); server-side PDF (stage 5; PDF here is the
browser's print of the report page); setup screens in the shell (4b); backfill of billing lines
for returns approved before this stage.

## 1. Defect completeness (carry-over, Caleb 2026-12-28)

1. New entry column `defect_needs_inspection`, label `Needs inspection`, after
   `defect_severity`, audience internal. Add it to `CORE_COLUMNS`, `ROUND_ENTRY_KEYS` and
   `NEVER_READ_ONLY`; a migration adds it to existing sheet templates (as
   `rounds/migrations/0006_templates_gain_entry_columns.py` did). Dropdown `Yes`, `No`
   (stop style); blank means No.
2. On a row whose result is `Fail - defect raised` (and on a row whose `defect_on_pass` is
   accepted), the defect needs: description, severity, and either `Labour required` filled or
   `Needs inspection` = Yes. Description and severity keep their 3b-2 checks. When labour is blank
   and Needs inspection is not Yes: `missing_required` with message
   `Labour required is required, or set Needs inspection to Yes.` on column `defect_labour`.
   Material and plant stay optional.
3. On approval the defect gets `needs_inspection` True when the cell is Yes. A `Yes` or `No` on a
   row with no defect is ignored (no exception).
4. Help sheet: the "To raise a defect" line becomes `To raise a defect: set Result to Fail -
   defect raised, then fill in the defect description, the defect severity and the labour
   required. If you cannot estimate the labour on site, set Needs inspection to Yes.` and the
   `Fail - defect raised` line says the same in short.
5. `sara_format` stays 3. A copy generated before this stage has no `defect_needs_inspection`
   column; importing it reads as No (the labour rule then applies). Golden files change; list why.

## 2. The billing module and the events it listens to

1. New module `sara/modules/billing` (label `billing`, verbose name `Billing`), laid out like
   the others (apps, models, api, events, admin, migrations, tests, guide page `billing`). It
   owns `BillingLine` (data-model 4.2).
2. Allowed dependencies (spec 11a.5, edit the spec in the same commit): billing -> core, and the
   `api.py`/`events.py` of returns, rounds, work_order_rules and pricing. Nothing imports
   billing except reports (api only). Add import-linter contracts: billing is in the
   "cross-module through api or events" list; returns, rounds, work_order_rules, pricing,
   class_library and quotes may not import billing. `make check` runs them.
3. `returns.events` publishes two Django signals (as `pricing.events` does), sent inside the
   approval transaction after the results, work order links and defects are written:
   - `return_approved`, with `return_id`, `round_id`, `user_id`;
   - `round_approved`, with `round_id`, `user_id`, sent only when this approval made the round
     `approved` (the last copy imported).
   Billing subscribes in its `AppConfig.ready()`. Receivers run in the same transaction: if a
   receiver raises, the approval rolls back. Returns never imports billing.
4. `returns.api` gains read functions billing needs (names exact):
   - `approved_results(return_id) -> list[dict]`: one dict per RoundResult of the return:
     `result_id, asset_id, asset_ref, class_id, class_name, group_id, rate_variant, result,
     date_serviced, location_path, work_orders` where `work_orders` is a list of
     `{frequency_id, frequency_code, rule_id}` from ResultWorkOrder.
   - `round_results(round_id) -> list[dict]`: the same for every result of the round.
5. `work_order_rules.api.rule_info(rule_ids) -> dict[int, dict]` (if no equivalent exists):
   `client_wo, contractor_wo, billable, billing_mode, fixed_amount, class_group_id,
   frequency_id, site_id, contract_id`; and `fixed_rules_for_round(site_id, frequency_ids, on) ->
   list[int]` (billable rules in fixed_per_round mode valid on `on`, scope ignored).

## 3. Unpriced exception (decision Caleb 2026-12-27)

1. Pricing registers an exception provider in its `sara_module["exception_providers"]`. Returns
   calls every registered provider from `_refresh` (through `core.registry`, never importing
   pricing) for each evaluated row whose result is `Pass` or `Fail - defect raised` and that has
   work orders. Interface (put it in `core/registry.py` docstring and the data-model):
   `provider(row: dict) -> list[dict]` where `row` = `{contract_id, class_id, rate_variant,
   work_orders: [{frequency_id, frequency_code, rule_id, billable, billing_mode}]}` and each
   returned dict is `{kind, message, column}` (message without the row prefix). Returns stores
   them like its own findings. A provider kind declares its actions in the provider entry:
   `{"kind": "unpriced", "actions": ["accept", "skip_row"], "check": <callable>}`.
2. Pricing's check: for each work order whose rule is billable and per asset,
   `find_rate(contract_id, "service", class_id, frequency_id, rate_variant)`; when None:
   kind `unpriced`, message `no rate for {class name} {frequency code}{ variant}.` (variant part
   ` ({variant})` only when the asset has one), column `asset_class`. One finding per unpriced
   frequency.
3. `unpriced` is not routine (it never joins `ROUTINE_KINDS`). It ranks after `not_billable`.
4. Re-check: `returns.api.recheck(return_id, user) -> int` re-runs `_refresh` and returns the
   number of open exceptions. Screen: a `Re-check` button in the Exceptions panel (Coordinator
   and Admin). After a rate line is added for the missing key, a re-check removes the
   exception (it is no longer raised). Approval always re-checks first (it already calls
   `_refresh`), so a rate added after an `accept` is billed.
5. Accepted `unpriced`: the result is recorded with its work order link; no billing line is
   written for that frequency; the Billing Report lists it under exceptions (6.4).

## 4. Billing lines at approval (decisions Caleb 2026-12-28)

1. Model `BillingLine` (data-model 4.2, plus what this brief adds): `round` -> core.Round
   PROTECT; `result` -> `returns.RoundResult` PROTECT, null for a lump sum; `frequency` ->
   core.Frequency PROTECT; `work_order_rule` -> `work_order_rules.WorkOrderRule` PROTECT;
   `rate_line` -> `pricing.RateLine` SET_NULL, null for a lump sum; copies taken at approval:
   `contract_number, client_wo, contractor_wo, asset_ref, class_name, client_group_code,
   client_class_code, client_asset_id, frequency_code, rate_variant, qty` (Decimal, 1 for an
   asset line and for a lump sum), `unit_price`, `total` (Decimal 12.2, `qty * unit_price`);
   `kind` (`asset` | `lump_sum`); `exported_at` (null). Unique (result, frequency) for asset
   lines; unique (round, work_order_rule) for lump sums (DB constraints). Never updated after
   it is written (a DB trigger refuses UPDATE of any column except `exported_at`).
2. On `return_approved`: for every result of the return whose result is `Pass` or `Fail -
   defect raised`, for every work order link whose rule is billable and per asset, where
   `find_rate` gives a price: one asset line. `Not tested`, `Removed` and `New asset` results
   (a new asset that was also serviced has result Pass or Fail and bills) never bill. A link
   with no rate (accepted unpriced) or a non-billable rule writes nothing.
3. On `round_approved`: one lump-sum line per billable fixed_per_round rule of the round's
   site valid on `planned_start or date.today()` for a frequency of the round, at least one
   result of the round being linked to it; `unit_price = total = fixed_amount`, `asset_ref`,
   `class_name` and the client codes blank. A fixed rule with no linked result bills nothing and
   is listed under the Billing Report's exceptions ("lump sum not billed: no results"). Results
   linked to a fixed rule never get asset lines; the report lists them under the lump sum at
   0.00.
4. Client codes: `client_class_code` is the ClientClassCode of the contract's client for the
   asset's class, `client_group_code` for its top-level class group, blank when none;
   `client_asset_id` is the asset's client asset ID field value when the field exists.
5. GST (decision 2): billing lines and the export carry amounts as priced on the rate card,
   never a tax amount. The Billing Report shows subtotal, GST and total from the contract's
   `gst_setting`: exclusive: GST = 10% of subtotal; inclusive: GST = subtotal / 11 (prices already
   include it), total = subtotal; none: GST 0. GST is computed once on the report's subtotal,
   rounded half up to the cent. The rate is setting `SARA_GST_RATE` (default `0.10`).
6. Protection: a RoundResult, WorkOrderRule or Round with billing lines cannot be deleted (PROTECT
   plus the 3b-1 per-link protected-delete test pattern). Demo `reset()` and
   `returns.api.delete_site_results` delete billing lines first through
   `billing.api.delete_site_lines(site_id) -> int` (the demo may import billing api; returns may
   not, so `delete_site_results` stays as is and the demo calls billing first).
7. `billing.api`: `lines_for_round(round_id) -> list[dict]`, `round_totals(round_id) -> dict`
   (`subtotal, gst, total, gst_setting, line_count`), `mark_exported(round_id) -> int`,
   `delete_site_lines(site_id) -> int`.

## 5. Scenario step 7 (`test_7_billing`)

Rewrite the docstring: "Stage 4. Approving a return writes one billing line per serviced
frequency of each Pass or Fail result whose rule is billable and per asset, priced from the
contract's rate lines by class, frequency and variant and frozen at approval; an accepted
unpriced item and a non-billable rule bill nothing; the round's lump sums bill once when the
round is approved." (Remove the quote line; quotes are 4c.)

1. In `test_1` (world setup), delete the 12M service rate line of one class used by exactly one
   Pass row of the scenario, so step 4 raises exactly one `unpriced` on that row; step 5 accepts
   it. Update the expected exception lists of steps 4 and 5 for it (find the row from the data,
   never a hard-coded row number).
2. Step 7 asserts, computing every expected value from the database rows (results, work order
   links, rules, rate lines), not hard-coded: the line count, each line's unit price equal to
   `find_rate` for its key, the copies (contract number, WOs, asset ref, class) equal to the
   rule and asset, the unpriced result has no 12M line, `round_totals` subtotal = sum of totals.
3. Then a rate change after approval (update the unit price of a billed rate line) leaves every
   billing line unchanged, and an UPDATE of `unit_price` on a line is refused by the database.
4. Then copy 2 is uploaded unchanged and approved; the round becomes approved and
   `round_approved` is sent once; DEMO-S1 has no fixed rule so no lump sum is written (lump sums
   are tested in section 10 on DEMO-S2).

## 6. Reports and the billing export

All in module `reports` (owns no tables; reads core models and other modules' `api.py`). Each
report is a server-rendered page in the app shell with a filter form, an `Export to Excel`
link (openpyxl, same rows and columns as the page) and a print stylesheet (`@media print`: no
menu, no buttons, tables fit A4 landscape, header row repeats). No scripts or fonts from the
internet. Money shown with two decimals and thousands separators.

1. Report providers: each report is declared in `reports`' `sara_module["report_providers"]` as
   `{key, title, url, perm, needs: {"core": [...], "roles": [...]}}`. The Reports index lists the
   providers whose needs are met (every core column key exists; every field role has at least one
   active Field); a provider whose needs are not met is not listed and its page answers 404.
2. Audience: every report page has `View: Internal | Customer` (default Internal for
   Coordinator and Admin, always Customer for Viewer). Customer leaves out internal-audience
   fields, tech notes and the defect estimates (5a.3); the Excel export follows the view.
3. Asset Register (filters: site required; location level filters as 3b-3 section 6; class
   group; status): one row per asset: asset ref, location path, subsystem, class, status,
   last serviced date (latest result's date serviced), client asset ID and client codes, the work
   order per frequency (`{frequency code}: {client WO}` for each frequency a rule covers the
   asset on today's date), then every active field as a column in field order (customer view:
   customer-audience fields only).
4. Assurance Report (filter: round required; group by: none | date serviced | technician
   initials): per site and subsystem: due (copy assets matched by a rule for a round frequency),
   serviced (Pass or Fail), not tested (each reason counted), not reported (due with no result),
   coverage % = serviced / due, one decimal, `-` when due is 0. With a grouping, rows per date or
   per initials under each subsystem (a result with two technicians counts under each, and the
   subsystem total counts it once). Not-reported assets are listed below the table.
5. Defect Report (filters: site required; severity; status, default open): description, asset
   ref, location path, severity, status, needs inspection, round, raised date; internal view adds
   material, labour and plant required. Tech notes never appear. Sorted by severity order, then
   location path.
6. Billing Report (filter: round required; Coordinator and Admin only): per work order (client
   WO, contractor WO, frequency): its asset lines (asset ref, class, variant, unit price, total)
   and a WO subtotal; lump sums with their rule's results listed underneath at 0.00; report
   subtotal, GST and total (4.5); a banner `Round not yet approved: {n} copies not imported` while
   the round is returned. Exceptions section, derived at report time: accepted `unpriced` items,
   results linked to non-billable rules, accepted `no_work_order` results, and fixed rules not
   billed (4.3), each with asset ref, frequency and reason.
7. Billing Export (Coordinator and Admin): `Export billing CSV` on the Billing Report: UTF-8 with
   BOM, comma separated, header row, columns `contract_number, client_wo, contractor_wo,
   asset_ref, client_asset_id, class, client_group_code, client_class_code, frequency, variant,
   qty, unit_price, total, kind`, one row per billing line ordered by client WO, asset ref,
   frequency. Downloading sets `exported_at` on lines that had none; the report shows `Exported
   {date}` per round once any line is exported. No internal fields.

## 7. Scenario step 8 (`test_8_reports`)

Rewrite the docstring to match section 6. Assert, from the data: the Assurance Report's due,
serviced, not tested and not reported counts for DEMO-S1 equal those counted from the results
and copy assets; coverage % for one subsystem; grouping by initials lists `AB` and `CD`
separately for the two-technician row; the Defect Report internal view shows the scenario defect
with its labour estimate and customer view does not, and tech notes never appear; the Billing
Report total equals `round_totals` and the accepted unpriced item is listed under exceptions; the
CSV has one row per billing line, the header of 6.7, and no tech notes text; the Asset Register
shows the moved asset at `Block A / Ground / Plant Room` and its work orders per frequency.

## 8. Screens and menu

1. Menu section `Reports` (spec 11c): Asset Register, Assurance Report, Defect Report (Viewer,
   Coordinator, Admin), Billing Report (Coordinator, Admin). Entries come from the providers, so a
   hidden provider has no menu entry.
2. Billing lines are viewable read-only in the admin (no add, change or delete permission for
   any role).
3. Help keys for every report page and button; `check_help` passes.

## 9. Guide

New `docs/guide/reports.md` (each report: what it shows, filters, internal vs customer view,
printing to PDF from the browser, Excel export) and `docs/guide/billing.md` (when lines are
written, frozen copies, lump sums, unpriced and re-check, GST, the CSV columns and
`exported_at`). Update `return-review.md` for `unpriced`, `Re-check` and the defect rule of
section 1.

## 10. Tests you must add (beyond sections 5 and 7)

1. Each frequency billed separately under bill-each; under supersede only the higher frequency
   bills (from the work order links).
2. Variant: a variant-required class prices from the variant's rate line; an asset with the
   other variant prices differently.
3. Lump sum on DEMO-S2 (fixed 950.00 CCTV 12M): written once when the round is approved, never
   at the first of two copies; its results listed at 0.00 and with no asset lines; a fixed rule
   with no linked result writes nothing and is listed under exceptions.
4. A receiver failure rolls the approval back (no results, no lines, copy still returned).
5. GST: exclusive, inclusive and none on the same lines give the 4.5 figures, with a case that
   rounds at half a cent.
6. Frozen copies: renaming the class, changing the client WO of the rule and the rate after
   approval change no line; the DB trigger refuses an UPDATE of `total` and allows
   `exported_at`.
7. Protected delete: deleting a billed result, rule or round is refused (per link).
8. Unpriced: raised only for billable per-asset rules; never for a fixed or non-billable rule;
   `accept_routine` leaves it open; a re-check after adding the rate line removes it; approval
   after accept writes no line for it and the report lists it.
9. Defect rule (section 1): Fail with labour, Fail with Needs inspection Yes and no labour, Fail
   with neither (exception on `defect_labour`), Needs inspection on a Pass row ignored; the
   defect's `needs_inspection` after approval.
10. Reports: a provider needing a field role no Field has is not listed and its URL gives 404;
    Viewer gets 403 on the Billing Report and the CSV, and always the customer view; customer
    view and Excel export leave out an internal-audience custom field; coverage `-` when due is 0.
11. CSV: BOM, header, row order, `exported_at` set once and not moved by a second download.
12. Import-linter: a test-only import of billing from returns fails the contract.

`make check` green; every module (billing and reports included) at 85% coverage or more.

## 11. Acceptance

1. `make check` green; the scenario shows steps 1 to 8 passed.
2. Billing totals equal an independent hand calculation on the demo data (Lucius's check).
3. Caleb opens each report in the play copy, prints one to PDF from the browser and exports one
   to Excel (his check).

## 12. Report and record

- Stage page `projects/sara/stage-4` (project-record): plan, decisions (as you make them),
  deviations, questions.
- Final message: branch and last commit; `make check` summary (tests, per-module coverage);
  scenario result per step; golden files changed and why; interface changes (spec 11b.2); anything
  not done and why; questions with your options.

## 13. Clarifications (dry run, 2026-12-28). These win over sections 1 to 12.

1. Scenario (replaces 5.1 and 5.4): the scenario has one copy, so step 6's approval makes the
   round approved and sends `round_approved` once; connect a recording receiver in step 5 and
   assert it in step 7. Step 7 uploads nothing. DEMO-S1 has no fixed rule, so no lump sum.
   Unpriced row: in `test_1` delete the 12M service rate line (class, variant) that exactly one
   Pass or Fail row with work orders at step 4 uses; with seed 1 that is the Demo Door Controller
   variant Small (row `refs[1]`); find it from the data and assert it is unique. Step 5 then has 5
   exceptions left (`left == 5`) and `("unpriced", "accept")` joins the resolved set. Deleting a
   rate line in `test_1` is a setup change; note it in the docstring.
2. Trigger (4.1): it refuses an UPDATE that changes any column except `exported_at`, and except
   `rate_line_id` changing to NULL (SET_NULL when a rate line is deleted).
3. Permissions (6, 8): billing lines are seen by Coordinator and Admin only and edited by nobody.
   In `core/roles.py` (authorised core edit) add `billingline` to `READ_ONLY` and a new set
   `NOT_FOR_VIEWER = {"billingline"}` whose view permission Viewer does not get. Asset Register,
   Assurance and Defect Report require `core.view_asset`; Billing Report and the CSV require
   `billing.view_billingline`.
4. Provider hook (3.1, 3.3): the provider entry is `{"kind": "unpriced", "actions": ["accept",
   "skip_row"], "check": "sara.modules.pricing.exceptions.unpriced"}`, resolved with
   `import_string` at first use. Returns merges provider kinds into `KINDS` and `RANK` (after
   `not_billable`, in registry order) at first use, never at import. Update
   `core/tests/test_registry.py:26`, which expects empty provider lists.
5. Provider row `rate_variant` (3.1) is the variant that will apply: the row's variant when given,
   else the asset's (`evaluate.py:443-445`).
6. Result dicts (2.4): `class_id`, `class_name`, `group_id`, `rate_variant` and `location_path`
   come from the result's asset as it is at approval.
7. `round_approved` (2.3): returns compares `Round.status` before and after
   `set_copy_status(..., "imported")`; `set_copy_status` keeps its signature.
8. Lump sums (replaces the rule choice in 4.3): written for the distinct billable fixed_per_round
   rules among the round's work order links. `fixed_rules_for_round` only feeds the
   "lump sum not billed: no results" exception.
9. GST (4.5): GST = subtotal x rate / (1 + rate) for inclusive, subtotal x rate for exclusive.
10. Needs inspection audience: customer (the customer sees that a defect waits for inspection).
    Label `Needs inspection`, no "(internal)". Section 1 "audience internal" is wrong.
    Messages use the template's labels (`ctx.label`), not fixed text.
11. Report availability (6.1) replaces spec 5a.6 for this stage: a report whose needs are not met
    is not listed and answers 404; edit spec 5a.6 to say so. Menu (8.1): `core/registry.py`
    (authorised) gains `report_menu(user)` listing available providers the user may see; the
    `Reports` menu section is built from it.
12. Spec and design edits in your commits: 11a.3 and 11a.5 gain the billing module; data-model 4.2
    gains `contract_number`, the client codes, `frequency`, `kind`. Import-linter: "nothing imports
    billing except reports and demo (api only)"; add `billing.models` and `billing.admin` to the
    `demo-via-api` and `modules-use-api-only` contracts; add billing to `MODULES` in
    `tests/test_boundaries.py`.
13. Help sheet (1.4): replace the lines at `workbook.py:52` and `:62`. The short line for
    `Fail - defect raised` is `Fail - defect raised: fill in the defect description, severity and
    labour required (or Needs inspection = Yes).`
14. Assurance grouping by technician (6.4, 7): group by the `tech_initials` text split on `/`, not
    by Technician links. Billing banner (6.6): shown while the round is not approved.
15. `docs/guide/reports.md` exists as a stub: rewrite it.
