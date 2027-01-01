# Stage 4a5-1b brief: report row filter, Plan a round screen

Agreed by Caleb 2027-01-01 during his first real-data dry run. Stage page: `projects/sara/stage-4a5-1b`.
Boundaries: `.importlinter` and spec sections 10 and 13; where this brief conflicts with them, stop and
report. Base: main 7b2375f (4a5-1 merged). Branch: `stage-4a5-1b-filter-plan`.

Loop link: a Coordinator plans a round on a screen (work order numbers pre-filled as in 4a5-1) and
fills the customer's handover and defect templates without the assets the customer does not want
on them (class code NA or TBC), while billing and the service summary still count every asset.
Scenario step 13.

## 1. Plan a round screen (rounds)

1. URL `rounds/new/`, name `rounds:plan`, permission `core.add_round` (Coordinator and Admin);
   page title and h1 `Plan a round`. The round list shows a `Plan a round` button (class `btn
   btn-primary`) linking to it for users with that permission.
2. Form fields (names exact): `site` (select of every site, label `<client code> <site code>
   <site name>`), `contract` (select of every contract with status active, label `<client code>
   <contract name>`), `period_label` (text, required, max 60), `frequencies` (one checkbox per
   Frequency, value = code, at least one), `planned_start`, `planned_end` (date inputs, optional).
3. Save calls `rounds.api.plan_round(site_id, contract_id, period_label, frequency_codes,
   planned_start, planned_end)` unchanged. Refusals shown on the form, nothing saved:
   `Choose the site.`, `Choose the contract.`, `Give the round a period label.`,
   `Tick at least one frequency.`, and every ValidationError from plan_round as its message
   (e.g. `The contract belongs to a different client than the site.`, `Planned end is before
   the planned start.`). Posted values are kept on a refused form.
4. Success: redirect to `rounds:round_detail` of the new round with the message
   `Round planned: <n> work order numbers set.` where n is the count of RoundWorkOrder rows the
   planning created (read through `work_order_rules.api.round_numbers`).
5. Django admin: `RoundAdmin.has_add_permission` returns False, so a round can no longer be
   added there (an admin-added round skipped planning and got no work order numbers). Editing
   and the list stay as they are.
6. Help: `docs/guide/round-generator.md` gains a section `## Plan a round` (what each field
   does, that work order numbers come from the previous round of the site and contract, else the
   rules); the page's help icon points at it. `check_help` passes.

## 2. Row filter on customer templates (customer_reports)

1. `CustomerTemplate` gains `filter_source` (CharField 80, blank) and `filter_values` (JSONField
   list of strings, default list). Migration `customer_reports` 0004.
2. Model `clean()` refusals (exact):
   - `filter_source` set but no values: `List at least one value to leave out.`
   - values but no source: `Choose the column the filter reads.`
   - source not a row source of the template's kind (`sources.is_source(kind, key)`), or
     `location_path`: `<key> is not a column source of this template.`
   - kind in `kinds.NON_ASSET_KINDS` (billing, billing summary, service summary) with a filter:
     `Billing and service summary templates include every row; they take no filter.`
3. Matching: a row is left out when `rows.text_of(row.get(filter_source, ""))` trimmed and
   lower-cased equals one of the values trimmed and lower-cased. The value `(blank)` matches an
   empty cell. Values are stored trimmed, empty entries dropped, duplicates (case-insensitive)
   dropped, order kept.
4. Where: `rows.build(kind, scope, leave_out=None)` gains an optional `leave_out` argument
   `(source_key, values)`; each asset-kind builder (round_handover, asset_register, defects)
   drops matching rows BEFORE its header values are computed, so `row_count`, `Various` and
   work order header sources reflect the kept rows only. `api.fill` passes the template's filter
   and puts `left_out` (int, rows dropped) and `filter` (`"<source label> is <v1>, <v2>"` or "")
   in the fill report, stored on TemplateFill like the rest of the report.
5. Editor: the template detail screen gains a panel `Leave out rows` (action slug `filter`, POST to
   `customer_reports:action`) with a select `filter_source` (`(no filter)` plus the kind's row
   sources by label, location_path excluded) and a textarea `filter_values` (one value per line).
   Saving runs `full_clean()` and shows the refusals beside the fields. The panel is not shown
   for NON_ASSET_KINDS. Copy to another client copies the filter.
6. Fill screen and preview: after a fill with `left_out` > 0 the page shows
   `<n> row(s) left out: <filter text>.` (`row` when n is 1).
7. Help: `docs/guide/customer-templates.md` gains `## Leave out rows` (example: leave out client
   class codes NA and TBC from a handover; billing and the service summary are never filtered).

## 3. Spec

Spec section 13: add the 4a5-1b line (row filter per customer template; Plan a round screen;
admin add refused) in the same style as the 4a5-1 line. Nothing else in the spec changes.

## 4. Not in this stage

Several filters per template, "keep only" filters, filters on billing, list-value pickers for the
filter, JavaScript on the plan screen (contract list narrowing by site), round templates, editing
frequencies of a planned round on a screen.

## 5. Tests and scenario

1. Tests for every refusal message above (model and screen), the success message count, the
   admin add refusal, matching (case, trim, `(blank)`), header values after filtering (row_count
   and a work order header source computed from kept rows only), NON_ASSET_KINDS refusing a
   filter, the editor panel save, copy to client, and the fill screen line. Module tests use other
   modules only through `api.py` (repo-root `tests/` may import anything).
2. Scenario step 13 (`test_13_plan_and_filter` in `tests/e2e/test_round_trip.py`, after step 12,
   which stays as it is): as a Coordinator through the test client, plan a round on the DEMO-S1
   site and contract on the new screen with the 6M frequency; assert the redirect message count
   equals the RoundWorkOrder rows for that round; set client class code `NA` on one demo class's
   ClientClassCode used by that round's handover; set the handover template filter to
   `client_class_code` / `NA` through the editor panel; fill the handover for a round with
   results (step 12's completed round or an approved demo round) and assert the rows of that class
   are absent, the fill report's `left_out` equals their count, and the billing summary for the
   same round still counts them.
3. `make check` green (it runs `pytest -n auto`), coverage floors held, `lint-imports` green,
   `check_help` green.

Performance: no per-row queries added; the filter is an in-memory pass over built rows.
