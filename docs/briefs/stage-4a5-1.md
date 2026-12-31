# Stage 4a5-1 brief: completed rounds in, work order numbers per round, service summary

Agreed by Caleb 2026-12-31 (spec section 13, 4a5 split into 4a5-1 and 4a5-2). Stage page:
`projects/sara/stage-4a5-1`. Boundaries: `.importlinter` and spec sections 10 and 13; where this brief conflicts with them, stop
and report. Base: main after the 4a4 merge. Branch: `stage-4a5-1-rounds`.

Loop link: a contractor who already serviced a site with their own workbook gets that round into
SARA and fills the customer's handover, defect report and a service summary from it, without
SARA's generated workbook ever going to site. Scenario step 12.

## 1. Site asset refs (core)

1. `Field.Role` gains `site_ref` ("Site asset ref"). At most one active field has it (model
   refusal `Only one field can be the site asset ref.`). Values are text, unique among the
   site's active assets (refusal `Site asset ref <x> is already on <asset ref>.`).
2. `Site` gains `ref_prefix` (text up to 10, blank allowed) and `next_ref_number` (positive
   integer, default 1). Admin shows both.
3. Creating an asset through core's api with a blank site ref, when a site_ref field exists and
   the site has a prefix, sets it to prefix + next number and increments the number (row lock;
   no gaps from rollbacks required). No prefix -> stays blank.
4. Register import (4a4): a column mapped to the site_ref field keeps its values. After an import
   the site's `next_ref_number` becomes 1 + the highest number among the site's refs that are the
   prefix followed by digits (only when that is higher). Undo does not lower it.
5. The asset record screen and the Asset Register show the site ref like any field.

## 2. Work order numbers per round (work_order_rules)

1. `RoundWorkOrder`: round (core.Round, PROTECT), rule (WorkOrderRule, PROTECT), client_wo,
   contractor_wo (text up to 100, blank allowed); unique (round, rule).
2. Planning a round creates one RoundWorkOrder per rule that applies to the round (same contract,
   site, a frequency of the round, valid on the round's planned start or, if blank, today).
   Numbers are copied from that rule's RoundWorkOrder on the latest earlier round of the same
   site and contract, else from the rule's own `client_wo` / `contractor_wo`.
3. Every place that reads a rule's numbers for a round (billing lines, result work orders,
   reports, customer template rows) reads the round's RoundWorkOrder instead, through
   `work_order_rules.api.round_numbers(round_id) -> {rule_id: {"client_wo", "contractor_wo"}}`.
   A rule with no RoundWorkOrder on the round (rounds planned before this stage) uses its own
   numbers. The rule's own numbers now mean "numbers for the first round".
4. Round screen gains `Work order numbers`: a grid (subsystem, frequency, scope, client WO,
   contractor WO), editable by Coordinators and Admins, read-only for others. Saving audits each
   change. Once a return of the round is approved the grid is read-only with
   `Work order numbers are fixed once a return is approved.`
5. `Import numbers` on the same screen: an .xlsx/.xlsm with a heading row; the user picks the
   columns for subsystem, frequency, client WO and (optional) contractor WO from the headings.
   Subsystem matches the rule's class group name (case-insensitive, trimmed); frequency matches a
   frequency code or name, or the start of the text (`6 Monthly`, `6M`, `6 monthly - CCTV`).
   Values `NA`, `N/A`, `-` and blank mean no number. A sheet line matching no rule of the round
   is listed `No rule for <subsystem> <frequency>.`; a rule with no line keeps its number. Two
   lines for one rule: `Two numbers for <subsystem> <frequency>.` and nothing is saved. Preview
   then Save.

## 3. Completed workbook import (new module `completed_import`)

A round planned in SARA takes a completed workbook in the contractor's own format. It becomes a
normal return on a copy of the round, so exceptions, approval, billing and reports are unchanged.

1. Models: `CompletedMapping` (client, name, heading_row, site_ref_heading, created/updated) with
   `CompletedColumn` (mapping, heading, target: a copy column key from
   `rounds.api.column_keys()` or blank = ignore) and `CompletedValueMap` (mapping, column key,
   source text, target text) for result values. Reading reuses register_import's reader through
   its api (one table per sheet, heading row, cached values, .xlsx/.xlsm, macros never run,
   5000-row limit and messages as 4a4).
2. Screen `Import a completed workbook` on the round (Coordinators and Admins; Viewers and
   Technicians refused): pick the copy (one copy of the round; message `Plan and allocate the
   round first.` when it has none), upload, choose the sheet(s) and heading row, map headings
   (a saved mapping of the client is picked when every mapped heading is present, by exact
   heading text), name the site ref heading, enter the service date (required:
   `Enter the date the round was serviced.`), map result values.
3. Result value map: every distinct non-blank value of the column mapped to `result` is listed
   once with a pick from the result words (Pass, Fail - defect raised, Not tested - no access,
   Not tested - other, Removed). Saved on the mapping (trimmed, case-insensitive source). Blank
   result = the row has no result.
4. Rows: matched to the copy's assets by the site ref (trimmed, case-insensitive). A ref on an
   asset of the site that is not on the copy -> the existing unknown-asset handling. A row with a
   ref matching no asset, or no ref, and any filled mapped value -> a new-asset row (its site ref
   kept as the new asset's ref). Rows with nothing mapped filled are skipped.
5. Cells are written as text keyed by column key, exactly as a generated copy's returned rows
   are; `date_serviced` gets the service date where the row has a result and the file has no
   mapped date. `tech_initials` keeps the file's text (the existing `/` split and unknown-initials
   handling apply).
6. `checksum_ok` for a matched row is False when any mapped pre-filled column (a column that is
   read-only for technicians on the copy, or a field value) differs from the asset's current
   value after the same text normalisation the generator uses, else True. So corrected
   details go through the existing change handling.
7. Hand-off: `returns.api.stage_rows(copy_id, rows, data, user, file_name) -> return id` stores
   the rows and runs the same checks as `stage_return` (same refusals for a copy with a staged
   return). The Return keeps the uploaded file and gains `source` (`generated` default,
   `completed`). The review, approval and send-back screens work unchanged; send back is not
   offered for `completed` returns (`Send back works only for SARA's own workbooks.`).
8. The import shows a preview before staging: rows read, matched, new, skipped blank, unmatched
   refs (first 20), value map gaps (`Map every result value first.`).

## 4. Service summary report (reports)

1. Report `Service summary` in the Reports menu: filters client (required), contract, sites
   (all by default), date from / to (on result date serviced). Rows: site, client WO, subsystem,
   class, frequency, serviced (results Pass or Fail - defect raised), passed, failed, not tested
   (both not-tested words). Sorted by site, client WO, subsystem, class, frequency months. A total
   row per site and a grand total. Excel download like the other reports.
2. A result with several frequencies counts once per frequency with that frequency's work order.
3. Customer templates (4a3): new kind `service_summary` with these columns as sources, scope as
   the report's filters.

## 5. Not in this stage

Rate card import, classification sheet import, task list import (4a5-2). Setup screens (4b).

## 6. Tests and scenario

1. Unit tests for every message above; site ref assignment and counter after import; round number
   copy from the previous round; number import matching (`6 Monthly`, `6M`, `NA`); value map;
   checksum_ok both ways; new-asset rows; service date; Send back refused for completed returns;
   service summary counts by hand.
2. Scenario step 12 (tests/e2e): on a new fictional site `DEMO-S6` with prefix `DS` and a
   site_ref field, import a register (4a4) with refs DS1..DS30, plan a round, import numbers from
   a fictional sheet (one `NA` line, one line with no rule), allocate one copy, import a fictional
   completed workbook (fixture built by a committed script: own headings, `Y`/`N` results, joined
   initials `AB/CD`, one changed model, one new asset with ref DS31, two blank-result rows),
   resolve exceptions, approve; assert billing lines carry the round's numbers, the service
   summary counts, a customer handover fill, and that a new asset added afterwards gets DS32.
3. Fixtures are fictional; never copy a customer's headings, sheet names or words.
4. `make check` green: import-linter contracts (completed_import uses other modules through their
   api only), coverage >= 85% per module including completed_import, goldens unchanged except
   where this brief changes them (list each).
5. Commits `stage 4a5-1: <section> - <what>`, body naming `projects/sara/stage-4a5-1`. Docs:
   spec section 10 and 13 lines, guide pages for site refs, round work order numbers, completed
   import and the service summary.

## 7. Clarifications (dry run against the 4a4 tip; these win over sections 1-6)

1. There is no ARCHITECTURE.md; `.importlinter` and spec sections 10 and 13 are the boundary
   reference.
2. For `completed` returns, evaluate takes the sheet keys from the mapped column keys stored on
   the Return, not from the file. A changed row is compared with the asset's current values, not
   the issued workbook. `stage_rows` sets each row's `sheet` to SARA's subsystem sheet title: from
   the matched asset's class, else from the mapped `subsystem` column. A new row with neither gets
   `Subsystem is required.`
3. `checksum_ok` is False when any mapped column other than the technician-entry columns differs
   from the asset's current value after `rounds.api.cell_text`. Read-only columns then raise the
   existing read_only_changed exception and are not applied (3.6 is replaced by this).
4. The import refuses until a column is mapped to `tech_initials` (`Map a column to Tech
   initials.`). The import screen has an optional `Initials for rows with none`; when filled, a
   row with a result and blank initials takes it. Without it the existing required rule applies.
5. `register_import.api` gains `check_name`, `sheet_names`, `read` and `text`. The Import numbers
   screen (2.5) lives in completed_import, linked from the round screen, and saves through
   `work_order_rules.api.set_round_numbers(round_id, {rule_id: {...}}, user)`.
6. A frequency matches its code (case-insensitive), or a leading `<n> month(s)`, `<n> monthly`
   or `<n>M` matched on months; `annual`, `annually` and `yearly` mean 12 months.
7. Site refs are assigned in `Asset.save()` for any single new asset with a blank site ref:
   core's api, returns approval or admin. Bulk `create_assets` does not assign; the register
   import updates the counter (1.4).
8. The site_ref field must be type Text and apply to every class (model refusal
   `The site asset ref must be a text field for every class.`). Uniqueness is per site among
   active assets, enforced in `ValueCleaner` including its bulk cache, with the 1.1 message; the
   per-client `unique` flag is not used for it. `Only one field can be the site asset ref.` comes
   from `Field.clean()`.
9. Round numbers are read where a round is known: billing lines, the review screen,
   `result_work_orders` and the round handover template. The Asset Register report and the
   register and defects templates keep the rule's own numbers.
10. Planning creates a RoundWorkOrder for every rule of the round's contract, site and
    frequencies valid on any day from planned start to planned end (blank end = start; blank start
    = today). A result whose rule has no RoundWorkOrder uses the rule's own numbers.
11. The grid lock (2.4) is "any copy of the round has status `imported`" read through rounds' api;
    work_order_rules never imports returns.
12. The completed import needs a round with exactly one copy (`A completed workbook needs a round
    with one copy.`). Copies with no generated file are listed for it; returning and approving set
    copy and round status as for generated copies.
13. Login roles are Admin, Coordinator and Viewer; "Technicians refused" in 3.2 is dropped.
14. Service summary: counts come from a new `returns.api.service_counts(client_id, contract_id,
    site_ids, date_from, date_to)`. A result with no work-order link (missing work order accepted)
    counts under client WO `(no work order)` and frequency `-`. The `service_summary` customer
    template kind takes the existing round or site scopes only; the report screen has the client,
    contract, sites and date filters.
15. Migrations: core 0025, work_order_rules 0009, returns 0007 (`source`), customer_reports 0003,
    completed_import 0001. Add completed_import to the modules-use-api-only contract. Goldens are
    not expected to change. Scenario step 12 runs last and deletes its site_ref field at the end,
    because fields are global and would add a column to every later workbook.
