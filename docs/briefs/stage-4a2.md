# Stage 4a2 brief: sites belong to the client; one site, many contracts; priority rank

Read first, in full: spec (`docs/spec-v1.md`) sections 1, 4, 5, 6, 8a, 10, 11a, 13 (4a2), 13a,
14; `docs/design/data-model.md` sections 1, 2, 3; `docs/briefs/stage-4.md` with its
clarifications; this brief. Where this brief and the spec differ, this brief wins for this stage;
say so in your report and edit the spec and data-model in the same commit as the code.

Decisions (Caleb 2026-12-29): a site belongs to the client (asset owner); a round belongs to one
contract; two contracts may not cover the same class group and frequency over the same scope and
dates at one site; severity levels carry a fixed priority rank 1 to 5 with each contract's own
labels; the Defect Report shows every contract at the site by default and is narrowed by filters
before print or export; no data migration (demo data only; start clean).

## 0. The loop link and the scenario steps (spec 13a rule 4)

Link: one site and one asset list serve several contracts; each contract's round goes out,
comes back, is approved and billed on its own; defects from both sort together. Steps 1 to 8 of
`tests/e2e/test_round_trip.py` stay green; new step 9 (section 7) turns green.

Build in this order, committing after each: 1 (model), 2 (rules and coverage), 3 (rounds and
workbooks), 4 (returns, billing, reports follow the round's contract), 5 (priority rank), 6
(Defect Report), 7 (demo second contract and scenario step 9), 8 (admin), 9 (docs), 10 (tests
still missing).

Placement: branch `stage-4a2-sites` from main at the commit that adds this brief. Never commit
to main, never push. Commit messages `stage 4a2: <section> - <what>`. No new packages. Record
each choice the brief leaves open on the stage page `projects/sara/stage-4a2` in the same commit.
Tests run in parallel (`make check`, `-n auto --dist loadfile`); keep new tests independent of
order and of other files.

Out of scope: new screens (4b); the map, works programme, quote and invoice checks (4e); in-house
crews as anything other than an ordinary contract; a register spreadsheet import (declined);
converting existing data.

## 1. Model

1. `Site.contract` is replaced by `Site.client` (FK Client, PROTECT, related_name `sites`).
   Ordering `client_id, code`. New constraint: `code` unique per client
   (`uniq_site_code_per_client`).
2. `Round` gains `contract` (FK Contract, PROTECT, related_name `rounds`, required). A round's
   contract must belong to its site's client: `Round.clean()` raises
   `The contract belongs to a different client than the site.` on field `contract`, and every
   api that creates a round checks the same.
3. Every read of a site's contract becomes the round's contract (`round.contract`) or the site's
   client (`site.client`). Find them all (`grep -rn "site.contract\|site__contract\|\.sites\b"`);
   none may remain outside migrations. `Contract.sites` no longer exists; a contract's sites are
   the sites its work order rules name (`work_order_rules.api.sites_for_contract(contract_id) ->
   list[int]`, distinct, ordered by site code).
4. Migration: schema only. Its first operation refuses to run when any Site or Round row exists,
   raising `Stage 4a2 changes how sites and rounds link to contracts. Reset the database (a fresh
   database, or sara_demo --reset) before migrating.` No data is converted. `sara_demo --reset`
   must work from an empty database after this migration.

## 2. Work order rules and coverage

1. `WorkOrderRule.clean()`: the site must belong to the rule's contract's client, message
   `The site belongs to a different client than the contract.` on field `site` (replaces the old
   different-contract check).
2. Overlap (spec 6.3) is checked across every contract at the site: `overlapping()` keeps its
   query (same site and frequency, related groups, intersecting dates and scope) regardless of
   contract. The message names the other rule's contract: each clash is described as
   `<contract name>: <rule describe()>`. Reason: one asset has one contractor per service type,
   so nothing is billed twice.
3. `covered_pairs`, `covered_subsystems`, `covered_group_frequencies` and `fixed_rules_for_round`
   gain a required keyword `contract_id` and look only at that contract's rules. Every caller
   passes the round's contract. `delete_site_rules(site_id)` stays site-wide.

## 3. Rounds and workbooks

1. `rounds.api.plan_round(site_id, contract_id, period_label, frequency_codes, planned_start=None,
   planned_end=None)`: contract is the second positional argument; validates client match.
2. `allocate(...)` splits only the assets this round covers: the site's active assets with at
   least one covered (class, frequency) pair under the round's contract for the round's
   frequencies on the planned start (today when blank). Other assets of the site are not in any
   copy of this round and raise no gap. Names in `values` that refer only to uncovered assets
   are unknown, with the existing message.
3. Workbook sheets: one per subsystem the round's contract covers at the site (3b-3 rule, now per
   contract). Severity dropdown, rates and the sheet template come from the round's contract.
4. Issue check: `Contract has no severity scale: set one up before issuing workbooks.` uses the
   round's contract.
5. File name: `<site code>_<contract number or contract id>_<period label>_copy<n>_v<version>.xlsx`
   (spaces and `/` replaced by `-`), so two contracts' rounds at one site and period never
   collide. Golden files change; list why.
6. Round list and round pages show Client (from the site) and Contract (name) columns; search
   matches either.

## 4. Returns, billing and reports follow the round's contract

1. Import, evaluate, approval, billing lines, unpriced checks, GST and the Billing Report take the
   contract from the round. A new-asset row in one contract's workbook creates the asset on the
   shared site; the other contract sees it in its next round if its rules cover the class.
2. Field checks and client class codes take the client from the asset's site.
3. Assurance and Billing Reports (per round) show the contract name in the subtitle. The Asset
   Register stays per site and lists every asset of the site whichever contract covers it; its
   work-order columns show every contract's work orders, unchanged in format.

## 5. Priority rank

1. `SeverityLevel.order` is renamed `rank` (PositiveSmallInteger, required). Check constraint
   `rank` between 1 and 5 (`severity_rank_1_to_5`); `rank` stays unique per scale. 1 is most
   urgent. A scale has 1 to 5 levels; ranks may skip (Critical 1, Non-critical 3,
   Recommendation 5). Labels (`name`) are the contract's own.
2. Shipped presets get ranks: `Critical / Non-critical / Recommendation` = 1, 3, 5;
   `Priority 1-4 with response times` = 1, 2, 3, 4; `Critical defect / Non-critical defect /
   Non-conformance` = 1, 3, 4. New preset `Critical / Safety / Compliance / Non-critical /
   Recommendation` = 1, 2, 3, 4, 5, colours as the other presets, no response times.
3. Everything that sorted by `order` sorts by `rank`. Workbook dropdowns list a contract's labels
   by rank. Admin shows rank beside the label and refuses a rank outside 1 to 5 with
   `Priority rank must be 1 (most urgent) to 5.`

## 6. Defect Report

1. One site (required), then filters, all optional: Contract (default All; choices are the
   contracts with a rule or a round at the site, by name), Class group (includes its
   descendants), Building (location level 1 of the site), Status (default Open; existing
   choices), Priority (`All`, `1 only`, `1 to 2`, `1 to 3`, `1 to 4`; default All). The old
   per-contract Severity filter goes.
2. Rows sort by rank, then location path, asset ref, defect id. Columns, in order: Priority
   (the rank number), Severity (the contract's label), Contract, Description, Asset, Location,
   Status, then the existing internal-only columns. Customer view drops the internal columns
   exactly as now; Priority, Severity and Contract stay.
3. A defect's contract is its round's contract; a defect with no round shows `-` and is kept by
   the All filter only.
4. Print and Excel export use exactly the filters on screen; the report heading lists them
   (`Contract: All`, `Priority: 1 to 2`, ...).

## 7. Demo second contract and scenario step 9

1. The generator adds, after everything it makes today (so seed 1 output for the first contract
   is unchanged), using its own `random.Random(seed + 4002)`: subsystem `Emergency Lighting`
   (code `SS-EML`) with classes `Demo Exit Sign` (`AC-EXIT`, no barcode, no variant, 14.00) and
   `Demo Emergency Luminaire` (`AC-EMLU`, no barcode, no variant, 16.00); 6 assets of them at
   DEMO-S1 across its existing locations; contract `Demo Electrical Services`, number `DEMO-ELE`,
   same client, active, exclusive GST; severity scale copied from the new five-level preset;
   rate lines for both classes at 6M and 12M; one work order rule at DEMO-S1 for the Emergency
   Lighting group at 6M, billable per asset, client WO `ELE-6M`. Nothing at DEMO-S2.
2. The first contract's rules, rates, rounds and billing totals do not change. Where an existing
   step's count changes because DEMO-S1 now holds more assets (the Asset Register), update the
   assertion and say why in the commit.
3. New `test_9_second_contract(world)`, after step 8:
   - a rule for the first contract covering Emergency Lighting at DEMO-S1, 6M, overlapping
     dates, is refused with the other contract's name in the message;
   - a round for `DEMO-ELE` at DEMO-S1, 6M, one copy: its workbook has exactly one subsystem
     sheet `Emergency Lighting` holding the 6 assets; the first contract's step-2 workbook held
     none of them;
   - a round for `DEMO-ELE` at a site of another client is refused (make one in the test);
   - the technician passes 5 rows and fails 1 with a defect of severity `Safety` (rank 2);
     import, approve; billing lines follow the stage 4 rules at `DEMO-ELE`'s 6M rates (assert the
     total, worked by hand in the test's comment), and no line of the first contract moved;
   - the Defect Report for DEMO-S1 with Contract All lists both contracts' open defects sorted by
     rank then location; Contract `DEMO-ELE` lists only the new one; Priority `1 to 2` drops
     ranks 3 to 5; the Excel export under a filter has the same rows as the page.

## 8. Admin

Site: client instead of contract. Round: contract, with list filter by contract. Work order
rule: site choices limited to the contract's client where the admin can. Severity level: rank.

## 9. Docs

Spec 1 to 14 and data-model 1 to 3 describe the new links; the guide pages for rounds, work
order rules and reports say a site is shared by every contract of its client and a round belongs
to one contract.

## 10. Tests still missing

Coverage stays at or above 85% per module. Add a test for each refusal message above, for the
file-name rule, and that `allocate` leaves another contract's assets out.

## Report

Last line `DONE-4A2`. Before it: commits, tests run, coverage per module, each spec or brief
divergence, each open choice you took.

## 11. Clarifications (dry run 2026-12-29; these win over sections 1 to 10)

1. Rule matching is per contract too. `rules_matching`, `rules_matching_levels` and
   `asset_work_orders` gain an optional keyword `contract_id`. Import, evaluate (work order
   links), Assurance and billing pass the round's contract; only the Asset Register calls them
   without it. Reason: a Fire 12M rule of contract B must never link to, or bill on, contract A's
   round.
2. `upsert_rule`'s lookup of an existing rule also filters by `contract_id`; another contract's
   rule is never updated, and the overlap check then refuses the new one.
3. Migrations: the schema migration (1.4, with its guard) is hand-written, since `client` and
   `contract` are non-null. Its guard runs forwards and backwards. Its message is
   `Stage 4a2 changes how sites and rounds link to contracts. Drop and recreate the database
   (or reset demo data with the previous code), then migrate.` A separate data migration re-ranks
   the shipped presets and adds the new five-level preset (5.2): shipped data, not user data.
4. Steps 1, 2, 3 and 8 of the scenario may change only to follow the new signatures, contract
   lookup by number (`Contract.objects.get(number="DEMO-001")` or the generator's existing
   number), `sites_for_contract`, and the Defect Report columns. List each change in the commit
   body. Demo tests (`sara/demo/tests/`) may change the same way, plus the counts the new
   subsystem moves; list each.
5. The generator creates the `Emergency Lighting` group and its two classes (they are demo data,
   like the 3b-3 Fire and Intercom extras) and `--reset` removes them; the class-group count
   after generate and reset equals the count before.
6. `dump()` lists the client's sites, assets, and every contract with its rules and rates.
   Regenerate `demo_seed1.json`; the commit says why (new contract, `rank`). The first contract's
   entries are otherwise unchanged.
7. Allocation test, per asset: an asset is covered when `covered_pairs(contract_id=...,
   [(its class, its location)], frequencies, on)` is non-empty. A subsystem name is known when
   `covered_subsystems` for the round's contract includes it (an empty covered subsystem stays
   valid, as Intercom at DEMO-S1 today). A building name is known when the site has that level-1
   location. An asset ref is known only for a covered asset.
8. Step 9 priority filter: also raise, in step 9, one more first-contract defect by direct api
   or an extra first-contract round as you choose, at rank 3 or lower urgency; then `1 to 2`
   must drop it and `1 only` must keep only rank 1.
9. Defect Report columns, in order: Priority, Severity, Contract, Description, Asset, Location,
   Status, Needs inspection, Round, Raised, then the internal-only columns as today. Defects with
   no asset but a location at the site are included and sort by their location path with asset
   ref blank.
10. Golden files: the file-name rule changes `rounds/tests/test_demo_round.py` expectations and no
    `round_seed1_copy*.json`; `demo_seed1.json` changes (item 6). `sara_demo_round` takes
    `--contract <number>` (default the first contract) and finds an existing round by site,
    contract and period.
11. Labels: `Round.__str__` and `data.rounds()` read `<site code> <contract number> <period>`;
    `data.sites()` reads `<client code> / <site code> <site name>`.
12. Step 9 data: DEMO-ELE contract dates as the first contract's; rule valid from 2026-01-01,
    open-ended; round period `2027-H1`, planned 2027-03-01 to 2027-03-31. Rates: 14.00 and 16.00
    are the 6M prices, 12M is 1.5 times (as the generator does elsewhere). The asserted figure is
    the billing subtotal ex-GST for seed 1. The failed row fills `Labour required` (stage 4
    brief 1.2).
13. Scale size: a severity scale holds at most 5 levels; `SeverityScale.clean()` and the admin
    inline (`max_num=5`) refuse a sixth with `A severity scale has at most 5 levels.`
14. `plan_round` checks the client match explicitly (it does not call `full_clean`).
15. The spec's 13 entry for 4a2 still says data moves with no loss and names fire and security;
    edit it to this brief (no data migration; Emergency Lighting second contract).
16. The section 1.3 grep also catches `make_site(` in `sara/core/tests/helpers.py` (give it a
    `client` argument) and `Site.objects.create(contract=` in the generator.
