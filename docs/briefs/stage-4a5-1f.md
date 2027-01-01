# Stage 4a5-1f brief: fewer exceptions at review (unpriced to billing, frequency not due) + class code admin

Agreed by Caleb 2027-01-01 (real-data dry run: 1,245 "no rate" and 289 "no single work order rule covers
3M" exceptions on one return; "no rate for console 3m shouldnt be a import error, it should be a billing
error in a different module"; class codes unusable in the admin with five classes named Controller).
Stage page: `projects/sara/stage-4a5-1f`. Base: main (after the 4a5-1e merge 551ce30 and this brief).
Branch: `stage-4a5-1f-fewer-exceptions`. Boundaries: `.importlinter`, spec sections 10, 11a, 13.
This stage changes spec decisions on purpose; section 5 gives the spec text.

Loop link: a coordinator approves a return whose only open exceptions are real questions about the
work; prices are billing's business and never block or hide a result. Scenario steps change (4.2).

## 1. Unpriced is billing's, not review's

1. Pricing no longer provides the `unpriced` exception: remove the provider entry from
   `pricing/apps.py` `sara_module["exception_providers"]`, the registry docstring example keeps working
   as documentation (change its example kind to a made-up `example_kind`). `pricing.exceptions.unpriced`
   is deleted with its tests. Existing `unpriced` ReturnException rows of staged returns disappear on
   the next check (`_refresh`), like any finding no longer raised; approved returns keep theirs as
   history.
2. Approval is unchanged: `write_asset_lines` still writes one line per billable per-asset work order
   link of a Pass/Fail result that has a rate, and skips links with no rate.
3. `billing.api.unpriced_links(round_id) -> list[dict]`: every billable per-asset work order link of an
   approved Pass/Fail result of the round that has no asset BillingLine for (result, frequency):
   `{"result_id", "asset_ref", "class_name", "frequency_code", "rate_variant", "client_wo", "reason"}`
   with reason `No rate for <class> <freq>[ (<variant>)]`. Computed, no new model.
4. `billing.api.price_again(round_id) -> int`: for each unpriced link that now has a rate, write its
   line exactly as approval would (same fields, same helper; refactor `write_asset_lines` so both share
   one per-link writer). Never writes a second line for a (result, frequency) that has one (the
   existing unique constraint stays the guard); never touches existing lines, exported or not.
   Returns the number written. Audit entry per round: `Priced again: <n> line(s)`.
5. Billing Report (`reports` billing page): a `Price again` button (POST, perm
   `returns.change_return` plus `billing.view_billingline` (billing lines stay read-only in roles), only when `unpriced_links` is not empty), message
   `Priced again: <n> line(s) added; <m> still without a rate.` The report's Exceptions section lists
   `unpriced_links` rows (asset ref, frequency, reason) instead of accepted `unpriced` exceptions; the
   non-billable and lump-sum rows stay. The billing CSV is unchanged (lines only).
6. Guide: `docs/guide/billing.md` section `## Results with no rate` (what is listed, add rates, Price
   again, nothing billed twice); `return-review.md` drops unpriced. `check_help` passes.

## 2. A frequency with no rule is not due for that asset

In `returns/evaluate.py` `_work_orders`, non-supersede rounds (every due frequency is a target):
1. A target frequency with NO matching rule for the row is not due for that asset: no exception, no
   work order link, not in `frequency_ids` (so the Service summary does not count it at that frequency).
2. Only when NONE of the round's frequencies has a matching rule for the row is `no work order` raised,
   once per row, message `no work order rule covers this asset for <codes joined with " or ">.`
   (e.g. `... for 3M or 6M.`), actions accept/skip row as today; an accepted one keeps today's effect
   (the row counts under `(no work order)` at the round's frequencies).
3. Two or more matching rules for one frequency stay an exception exactly as today
   (`no single work order rule covers <freq>.`): that is a real clash.
4. Supersede rounds unchanged. Single-frequency rounds: unchanged in effect (no rule = the exception).
5. The Billing Report's `Accepted with no work order` rows and `reports.data` regexes follow the new
   message.

## 3. Class code admin (core admin only)

1. `AssetClass.__str__` returns `<subsystem> / <class>` where subsystem is the class's top-level group
   name (e.g. `Intercom / Controller`), so every admin select and list names the subsystem. Check no
   screen, export, report or template relies on `str(asset_class)` being the bare name (grep `{{ ...class }}`
   and `str(`); where one does, use `.name` there. Reports and workbooks must show bare class names as
   today.
2. `ClientClassCodeAdmin`: columns client, subsystem (top-level group of the class, or the group itself
   for a group code), class (bare name, blank for a group code), code, barcode required; default order
   client, subsystem, class name (group codes first within their subsystem); `search_fields` code,
   class name, group name; filters client, barcode required, subsystem. The asset class and class group
   selects on the change form are ordered by subsystem then name.
3. `AssetClassAdmin` list: subsystem column, ordered by subsystem then name, search on name.
4. No model fields change (ordering may be done in the admin queryset; no migration needed; if Django
   needs one for Meta.ordering, do not change Meta.ordering).

## 4. Tests and scenario

1. Tests: no `unpriced` exception is raised anywhere; `unpriced_links` and `price_again` (adds only
   the newly priced, twice in a row adds 0, exported lines untouched, variant suffix); the report button
   (perms, hidden when none, message); section 2 cases (3M+6M round: class with only a 6M rule gets one
   6M link, no exception, counted at 6M only; class with no rule at all gets one exception with
   `3M or 6M`; two 6M rules still clash; supersede and single-frequency unchanged); section 3 (str,
   admin list order and columns via the test client, search finds by code and class name).
2. Scenario `tests/e2e/test_round_trip.py`: steps that expect `unpriced` exceptions change to the new
   rule: the 12M rate removed in test_2 gives no review exception; at the billing step the link shows in
   the report's Exceptions as `No rate for ...`, then the test adds the rate back, presses Price again
   and gets exactly one new line; all other assertions hold. Update docstrings to say why.
3. `make check` green (`-n auto`), coverage floors held, `lint-imports` green, `check_help` green,
   `makemigrations --check` clean.

## 5. Spec text (edit `docs/spec-v1.md` in the section 1 commit)

In the 2026-12-27 decision replace "an unpriced result is an exception resolved by accept (recorded, no
billing line, listed under the Billing Report's exceptions), skip row, or fixing the rate card and
re-checking the return before approval." with "an unpriced result is not a review exception (Caleb
2027-01-01): approval writes lines for priced links only; the Billing Report lists links with no rate
and `Price again` bills them once rates exist, never twice." and add a decision line:
"- 2027-01-01 (Caleb): in a round with several frequencies, a frequency with no work order rule for an
asset is not due for that asset (no exception); the exception stays only when no frequency has a rule,
and when two rules clash."
