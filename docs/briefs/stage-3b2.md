# Stage 3b-2 brief: Return Review (the workbook comes back)

Read first, in full: spec (`docs/spec-v1.md`) sections 5 (with "Integrity rules"), 5a, 6, 7, 9,
11a, 11b, 11c, 13, 13a, 14; `docs/design/data-model.md` sections 3, 7, 8, 9; this brief; then
`docs/briefs/stage-3b1.md` sections 4 and 8 (the workbook you are reading back, and the scenario
you are continuing). Where this brief and the spec differ, this brief wins for this stage; say so
in your report.

## 0. The loop link and the scenario steps (spec 13a rule 4)

Link: technician -> import -> register, results and defects. After this stage a coordinator
uploads a filled-in copy, sees what it would change and what needs a decision, resolves each
exception, approves, and the register, results, work orders per frequency and defects are
written. Scenario steps 4, 5 and 6 turn green; 7 and 8 stay xfail (stage 4); 1 to 3 may only
gain checks.

Build in this order, committing after each: section 2 (carry-overs), 3 (models), 4 (staging and
checks), 5 (review, resolve, reject), 6 (approval), 8 (scenario steps 4 to 6), then 7 (screens),
9 (guide), 10 (tests still missing). The data path through `returns.api` must work and be
tested before any screen is built. If you run short of time, stop after a commit; screens are
the part that may be unfinished, never the data path.

## 1. Placement

- Branch `stage-3b2-import` from main at the commit that adds this brief. Never commit to main,
  never push. Commit messages `stage 3b-2: <section> - <what>`.
- All new code is in `sara/modules/returns/` (plus core for section 2 and its guide page).
  Returns may use `rounds.api`, `class_library.api`, `work_order_rules.api` and core models;
  rounds must still not import returns. No `.importlinter` change is expected; if one is
  needed, stop and ask.
- No new packages. Workbooks are read with openpyxl (`load_workbook(..., data_only=True)`).

## 2. Carry-overs from grading 3b-1 (Caleb, 2026-12-26)

1. One test per protected link. For every `on_delete=PROTECT` foreign key that guards the
   evidence chain (spec 5 integrity rule 1), a test builds a parent with exactly one
   dependent through that link and nothing else, and asserts the delete is refused
   (`ProtectedError`). A parent with several protected children must not be able to pass the
   test through another link. Parametrise over the links; name each case after the link.
2. The database refuses renaming an asset class or a manufacturer to a name equal
   (case-insensitive, trimmed) to an alias of any class (or manufacturer), with the 3b-1
   section 2.5 message `'<name>' is already a name or alias of <other>.` Test with raw SQL.
3. The database refuses a work order rule scope link to a location that is not on the rule's
   site or is not a scope node (level 1, or level 1 + level 2, with levels 3 and 4 blank), with
   the message `A rule's scope location must be a level 1 or level 2 location on the rule's
   site.` Test with raw SQL.

## 3. Models (returns module)

1. `Return` (exists): add `checked_at` (datetime, null), `approved_by`/`approved_at`,
   `rejected_by`/`rejected_at` (null). Statuses stay staged, approved, rejected.
2. `ReturnRow`: return (CASCADE), sheet (text), row_number (int, the Excel row), asset (FK
   core.Asset, null, PROTECT; blank for a new row), cells (JSON: column key -> value as text,
   dates as YYYY-MM-DD, blank cells left out), checksum_ok (bool, null for new rows), kind
   (`result`, `changed_only`, `new`, `blank`), skipped (bool, default false). Unique
   (return, sheet, row_number).
3. `ReturnException`: return (CASCADE), row (FK ReturnRow, null), kind (section 4.4 codes),
   message (text), actions (JSON list of the allowed actions), resolution (blank, `accept`,
   `skip_row`, `pick`), picked_id (int, null: the id of the picked class, location or
   manufacturer), resolved_by/resolved_at (null).
4. `ResultWorkOrder`: result (FK RoundResult, PROTECT), frequency (FK core.Frequency, PROTECT),
   rule (FK `work_order_rules.WorkOrderRule`, PROTECT). Unique (result, frequency). The work
   order each serviced frequency falls under; stage 4 bills from it.
5. Staged returns write nothing to the register, results or defects. Only approval (section 6)
   does.

## 4. Upload and staging: `returns.api.stage_return(copy_id, data, user) -> int`

### 4.1 Workbook checks (refused with `ValidationError`, nothing stored)

In this order; messages exact (`{}` filled in):

1. Not readable as xlsx, or no Meta sheet, or no `sara_format`:
   `This is not a SARA round workbook.`
2. `sara_format` is not 3: `This workbook is format {x}; SARA imports format 3 only. Generate
   a new copy.`
3. Meta `round_id`/`copy_number` differ from the chosen copy: `This workbook is copy {n} of
   round {site code} {period label}, not the copy you chose.` (When the round is not in SARA,
   use `This workbook's round is not in SARA.`)
4. Copy void: `This copy is void.` Copy imported: `This copy is already imported.`
5. Meta `workbook_version` is not the copy's current version: `This is version {v}; the current
   version of this copy is {current}. Ask the technician to fill in the current version.`
6. Meta `checksum` differs from the copy's stored checksum: `The workbook's Meta sheet has been
   changed; it cannot be imported.`
7. The copy already has a staged return: `Copy {n} already has a return waiting for review.
   Reject it first.`

On success: `Return` saved with the file and the user, status staged; copy status `returned`;
round status `returned` if it was `issued`. Then 4.2 to 4.4 run and `checked_at` is set.

### 4.2 Reading rows

- Subsystem sheets only (not Tasks, Help, Lists, Meta). Columns are found by the key in row 1,
  never by position. Data starts at row 3.
- A row with an asset ref: must be an asset on this copy (`CopyAsset`); otherwise exception
  `unknown_asset`. The same ref twice: `duplicate_row` on the second.
- Row checksum: recomputed with `rounds.api` (expose `row_checksum` and the pre-filled key
  list through `rounds.api` if they are not there; do not import `rounds.workbook`).
- kind: `result` when the result cell is filled; `changed_only` when the result is blank but
  the checksum fails (the technician corrected a pre-filled value); `blank` when the result is
  blank and the checksum holds (not reported); `new` for a row without an asset ref with any
  cell filled. Fully blank rows are ignored.

### 4.3 What a row means

1. Changes: only for rows whose checksum fails. Each pre-filled column whose value differs
   from the asset's current value in the register is a change (old, new). A row whose
   checksum holds changes nothing, even if the register moved on since the copy was
   generated. A read-only column that differs gives `read_only_changed` (never applied).
2. Field values are cleaned with `core.fields.clean_values(..., at=<copy generated_at>)`, so a
   value-list item retired after generation is still accepted. Each problem is a `bad_value`.
3. Location: the level cells must name an existing location of the site; otherwise
   `new_location` (accept creates it on approval; pick chooses an existing one).
4. Class (new rows, or a changed class): an exact name or alias (case-insensitive) of a class
   under the sheet's subsystem; otherwise `unknown_class` (pick only). The text "Other" is
   always `unknown_class`. A changed class on an existing asset is `class_changed` (accept
   applies it).
5. Manufacturer: a name or alias; otherwise `unknown_manufacturer` (pick only; on approval the
   written text is saved as an alias of the picked manufacturer, unless it already is one).
6. Required: when the result is filled, `tech_initials` and `date_serviced` are required; a
   Fail needs a defect description and a severity of the contract's scale. Each missing value
   is `missing_required`.
7. Initials: split on `/`; each part must be a technician's initials (case-insensitive);
   otherwise `unknown_initials` (accept keeps the text as written and links only the known
   technicians).
8. Defect text on a row whose result is not Fail: `defect_on_pass` (accept raises the defect
   anyway).
9. Parent barcode: must be an active container on the site, or the barcode of a new row in the
   same return whose class is a container; otherwise `parent_unresolved` (accept leaves no
   parent). A child whose location differs from its parent's: `child_elsewhere` (accept).
   Removing a container that has active children: `container_has_children` (accept; the
   children keep their parent link cleared).
10. Unique fields (barcode): a value used by another active asset of the client is a
    `bad_value` (from `clean_values`); the same value on two rows of the return is
    `duplicate_value` on the second.
11. A `changed_only` row: `no_result` (accept applies the changes; the asset stays not
    reported).
12. Work orders, for rows of result Pass or Fail (spec 6): for each frequency due in the round,
    `work_order_rules.api.rules_matching(site, class, frequency, location, date_serviced)`.
    None, or more than one: `no_work_order` naming the frequency (accept records the result
    without a work order for that frequency). A matched rule that is not billable:
    `not_billable` (accept). Under "higher frequency supersedes", only the highest frequency
    with a matching rule gets a work order.
13. New rows: the result may be blank (recorded as `New asset`) or any value except `Removed`
    (`bad_value`).

### 4.4 Exception kinds, actions and messages

`row` is the Excel row; `{sheet}` the sheet title. Messages start `{sheet} row {row}: `.

| kind | actions | message after the prefix |
|---|---|---|
| unknown_asset | skip_row | `asset {ref} is not on this copy.` |
| duplicate_row | skip_row | `asset {ref} appears twice; this row is ignored unless you accept it instead.` |
| read_only_changed | accept | `{label} is read-only; the change to '{value}' will not be applied.` |
| bad_value | skip_row | the `clean_values` problem text |
| new_location | accept, pick, skip_row | `location {path} is new.` |
| unknown_class | pick, skip_row | `class '{text}' is not a class of {subsystem}.` |
| class_changed | accept, skip_row | `class changes from {old} to {new}.` |
| unknown_manufacturer | pick, skip_row | `manufacturer '{text}' is not in the list.` |
| missing_required | skip_row | `{label} is required.` |
| unknown_initials | accept, skip_row | `initials '{text}' are not all technicians.` |
| defect_on_pass | accept, skip_row | `a defect is described but the result is {result}.` |
| parent_unresolved | accept, skip_row | `parent barcode {barcode} is not a container on this site.` |
| child_elsewhere | accept | `the asset is not at its parent's location.` |
| container_has_children | accept, skip_row | `{n} active assets are inside this container.` |
| duplicate_value | skip_row | `{label} {value} is also on row {other}.` |
| no_result | accept, skip_row | `values were changed but no result was given.` |
| no_work_order | accept, skip_row | `no single work order rule covers {frequency}.` |
| not_billable | accept | `the work order rule for {frequency} is not billable.` |

`skip_row` marks the row skipped: nothing from it is written, and an existing asset on it
counts as not reported. Rows are checked in sheet order, then row order; exceptions are listed
in that order.

## 5. Review, resolve, reject

1. `review(return_id) -> dict` with keys `summary`, `exceptions`, `new_assets`, `changes`,
   `results`, `defects`, `removals`, `not_reported`, each a list of plain dicts (summary is a
   dict of counts). `results` items carry `asset_ref` (blank for new), `result`,
   `tech_initials`, `date_serviced`, `frequencies` (codes) and `work_orders` (list of
   `{"frequency", "client_wo", "contractor_wo"}`). `not_reported` lists every asset on the copy
   with no `result` row (including skipped and `changed_only` rows), with ref, location and
   class. Exceptions carry `id`, `kind`, `sheet`, `row`, `message`, `actions`, `resolution`.
2. `resolve(exception_id, action, user, picked_id=None)`: the action must be one of the
   exception's actions (`ValidationError` otherwise: `That action is not allowed for this
   exception.`); `pick` needs a `picked_id` of the right kind on the right site or subsystem.
   Resolving again replaces the earlier resolution. A staged return only.
3. `reject(return_id, user)`: status rejected; the copy goes back to `issued` (same version, so
   the technician fixes the same file and it is uploaded again).

## 6. Approval: `approve(return_id, user) -> dict`

Refused while any exception is unresolved: `Resolve every exception before approving ({n}
left).` One transaction; every write goes through the ORM so the audit log records it with
the user. Then, in this order:

1. Accepted new locations are created.
2. New rows become assets (asset ref issued, site, location, class, field values, rate
   variant), are added to the copy (`CopyAsset`), and parents are set once every new asset
   exists (a child may name a container on another new row).
3. Changes are applied to existing assets (field values, location, accepted class change).
   Picked manufacturers save the written text as an alias.
4. One `RoundResult` per `result` and `new` row not skipped: result (`New asset` when blank on
   a new row), `tech_initials` as written, technicians (resolved), date serviced, tech notes,
   `values` = every field value on the row after cleaning (the service evidence), and
   `frequencies` = for Pass and Fail, every frequency due that got a work order or whose
   `no_work_order` was accepted; empty for other results.
5. `ResultWorkOrder` per Pass or Fail result and matched frequency (section 4.3 item 12).
6. A `Defect` per Fail (and per accepted `defect_on_pass`): asset, its location, round,
   description, severity (by name in the contract's scale), material, labour and plant.
7. `Removed`: the asset's status becomes removed.
8. Return approved (who, when); copy `imported`; round `approved` when every copy that is not
   void is imported.
9. Returns counts: `{"new_assets", "changed_assets", "results", "work_orders", "defects",
   "removed", "not_reported"}`.

`result_work_orders(round_id) -> list[dict]` (ordered by asset ref, then frequency months):
`asset_ref`, `frequency`, `rule_id`, `client_wo`, `contractor_wo`. Stage 4 reads this.

## 7. Screens (spec 11c; after section 8 is green)

1. The Returns section's menu entries become shell screens (replacing the admin links): a list
   screen `returns.returns` (round, site, copy, uploaded by/at, exceptions left, status), with
   primary action "Upload return": a form choosing an issued or returned copy and a file. A
   refusal shows the 4.1 message on the form.
2. A record screen `returns.return` with panels Summary (required), Exceptions, New assets,
   Changes, Results, Defects, Not reported, History. Each exception shows its message and one
   button per allowed action; `pick` shows a dropdown of the valid choices. Actions top right:
   Approve (shows the refusal message while exceptions are left) and Reject (with a
   confirmation).
3. Internal values (tech notes, estimates) are shown here: Return Review is an internal screen
   (spec 5a.3).
4. "Needs you": one item per staged return, `{site code} {period label} copy {n}: return
   waiting for review ({k} exceptions left)`, linking to the return.
5. Permissions: Coordinator and Admin upload, resolve, approve and reject; Viewer sees only.
   Keep `sync_roles` in step.
6. Help keys on every screen and panel (section 9).

## 8. The scenario, steps 4 to 6 (`tests/e2e/test_round_trip.py`)

Replace the three xfails with assertions; keep steps 1 to 3 (you may add checks). Use the
workbook step 3 produced.

1. `test_4_import`: an upload of the step 2 original with Meta `copy_number` changed is refused
   with the 4.1 message; so is a file with a row edited in the Meta sheet. Then the filled
   workbook is staged: return staged, copy returned, round returned. The exceptions are
   exactly those the scenario causes, by kind and row; at least `unknown_initials` on the AB/CD
   row and `no_result` on the corrected-serial row. Assert the full list.
2. `test_5_review`: `review()` shows 1 new asset, the serial change (old and new), the results
   of the 8 reported rows, 1 defect with its three estimates, 1 removal, and every other asset
   of the copy as not reported. Each Pass and Fail result lists one work order per frequency
   due (6M and 12M, bill each frequency). `approve()` is refused with the 6 message. Then every
   exception is resolved (accept, or pick where accept is not allowed).
3. `test_6_approve`: `approve()`; then from the database: the corrected serial is the
   register value; the removed asset is removed; the new asset has an `A` + 6 digit ref, its
   location and class, and is on the copy; 8 `RoundResult`s with the written initials, DT1 rows
   linked to technician DT1, the Fail row's tech notes; `ResultWorkOrder`s = 2 per Pass and Fail
   result; one open `Defect` with material "1 x detector", labour "1 hour", plant "Ladder";
   audit entries for the new asset, the change and the result carry the user; copy imported;
   round approved; `result_work_orders(round)` agrees with the database.

Steps 7 and 8 stay xfail with their docstrings.

## 9. Guide

Rewrite `docs/guide/return-review.md` (300 words or more) with sections: Overview, Uploading a
return, Checks on upload, Exceptions (every kind, in plain words, with what each action does),
Approving, Rejecting and re-uploading, Not reported assets. Help keys of every new screen and
panel point at these sections; `check_help` passes.

## 10. Tests you must add (beyond section 8)

1. Each 4.1 refusal, with its exact message.
2. Each exception kind of 4.4: one row that causes it, its message, and each of its actions
   (what approval then writes).
3. A row whose checksum holds while the register has changed since generation: no change is
   written.
4. A retired value-list item accepted because it was current when the copy was generated.
5. Two copies of one round imported separately: after the first, the round is `returned`;
   after the second, `approved`; neither import touches the other copy's assets.
6. Higher frequency supersedes: one work order per result (the highest frequency); the result's
   frequencies still list both.
7. A child naming a container on another new row of the same return is linked to it.
8. Rejecting and re-uploading the same file works; uploading while a return is staged is
   refused.
9. Approval is all or nothing: a failure part way (force one) leaves the register, results and
   defects unchanged.
10. Screens: Coordinator can upload, resolve and approve; Viewer gets 403 on each.

`make check` green; every module at 85% coverage or more; golden files unchanged unless you list
why.

## 11. Acceptance

1. `make check` green; the scenario shows steps 1 to 6 passed and 7, 8 xfailed.
2. Section 2's three items hold, through raw SQL where stated.
3. Caleb fills a copy of `sara_demo_round --seed 1` in Excel, uploads it in the shell, resolves
   the exceptions and approves, and sees the register, results and defects change (his check,
   not yours to claim).

## 12. Report and record

- Stage page `projects/sara/stage-3b2` (project-record): plan, decisions, deviations, questions.
- Final message: branch and last commit; `make check` summary (tests, per-module coverage);
  scenario result per step; anything not done and why; questions with your options.

## 13. Clarifications (from a dry run against the code, before the build started)

These win over sections 1 to 12 where they differ.

1. Audit user. Add to `core/audit.py` a context manager `acting_user(user)` that `_current_user()`
   checks before the request. Every `returns.api` function that writes runs inside it, so api
   calls outside a request (tests, the scenario) record the user. This core change is allowed.
2. `rounds.api` additions are allowed (returns still imports only `rounds.api` from rounds):
   `row_checksum(asset_ref, pairs)`; `ENTRY_KEYS` (= `ROUND_ENTRY_KEYS`); `cell_text(value) ->
   str` (None -> "", date or datetime -> YYYY-MM-DD, int or float -> the same text the
   generator writes for numbers, anything else `str`); `copy_info(copy_id) -> dict` (round_id,
   copy_number, status, version, checksum, generated_at, site_code, period_label, file bytes of
   the issued workbook, and the template columns with key, label, read_only, required of the
   template used at generation); `copy_asset_ids(copy_id)`, `add_copy_asset(copy_id, asset_id)`,
   `set_copy_status(copy_id, status)`. Rounds keeps the round status rules it owns; returns
   asks through the api.
3. Row checksum pairs: the sheet's row-1 keys from column C on, minus `ENTRY_KEYS`, in column
   order, each value through `cell_text`. A row without an asset ref is `new` only when a cell
   other than `subsystem` is filled (blank rows carry the subsystem pre-filled).
4. Meta check (4.1.6): recompute the generator's payload from Meta (`round_id`,
   `copy_number`, `workbook_version`, `template_version` as integers) and each sheet's columns A
   and B; refuse when it, or the Meta `checksum` cell, differs from the copy's stored checksum.
   Meta values are text: compare as integers. In section 8 the Meta edit changes
   `template_version`.
5. Changes (4.3.1): a change is a pre-filled column whose value differs from the same cell of
   the copy's issued workbook (`copy_info` file bytes), compared after `cell_text` and
   cleaning. A change is applied over the register's value. A coordinator's edit to the
   register after generation is therefore never reverted by an unedited cell. Class text also
   matches the display path the sheet shows (for example "Panels / Power supply").
6. Approval writes cleaned values directly and does not call `Asset.full_clean()` (its
   `clean_values` has no `at`, so a retired item would fail). Values are cleaned with
   `at=copy generated_at`; site, location and parent rules are checked in code.
7. Higher frequency supersedes: every frequency due is matched; only the highest frequency
   with a matching rule gets a `ResultWorkOrder`; `frequencies` lists every frequency due that
   has a matching rule or an accepted `no_work_order`. A lower frequency with no rule raises
   nothing under supersede.
8. `resolve()` with `pick` re-runs the location, class and work order checks of that row;
   exceptions that no longer apply are deleted, new ones added. A row whose location or class is
   unresolved raises no `no_work_order` until it is resolved.
9. More `bad_value` cases, message `{label}: '{value}' is not a valid {label}.`: a result not in
   the list, an unreadable date serviced, a severity not on the contract's scale, `Removed` on a
   new row. More `missing_required` cases: a new container without a barcode, a rate variant
   when the class requires one, a template-required column on a result row, a severity on an
   accepted `defect_on_pass` (so a defect can always be built).
10. Ordering: exceptions by sheet (workbook order), row, then the order of the 4.4 table, several
    `bad_value`s in column order; new asset refs issued in sheet then row order; `review` lists
    in sheet and row order, `not_reported` by asset ref; `summary` holds the 6.9 counts plus
    `exceptions_left`.
11. The same written manufacturer text picked as two different manufacturers is refused at
    approval: `Manufacturer '{text}' is picked as two different manufacturers.` A new location
    named on several rows is created once.
12. `ReturnException.row` is CASCADE. `returns.api.delete_site_results` deletes
    `ResultWorkOrder`, then results, then returns (rows and exceptions go with them). Section
    2.3's trigger lives in a `work_order_rules` migration (allowed).
13. Section 2.1 covers every PROTECT foreign key in `sara` whose target is Client, Contract,
    Site, Location, Asset, Round, WorkbookCopy, Return, RoundResult, Defect or WorkOrderRule,
    found through `_meta` so a new link is covered automatically; a link the test cannot build
    fails the test (not skipped). Do not reuse the one shared chain of `tests/evidence.py`.
14. Reject: the round goes back to `issued` when no copy of it is `returned`. Re-generating a
    copy whose return is staged is refused by `rounds.api.generate` with `Copy {n} has a return
    waiting for review. Approve or reject it first.`
15. Section 8 wins over 3b-1 section 8 and the step docstrings: "AB/CD" are not technicians;
    accepting `unknown_initials` links none. Update the docstrings of steps 4 to 6 to what they
    now assert. The expected exceptions are `unknown_initials` on the AB/CD row and `no_result`
    on the corrected-serial row, found from the asset refs the scenario used (not hard-coded row
    numbers), and no others.
16. Rule billable means the work order rule's flag; the class flag is for stage 4.
17. Deferred to stage 4 (do not build): "unpriced" exceptions, import golden files, events, the
    registry's exception providers.
