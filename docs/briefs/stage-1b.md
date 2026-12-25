# Stage 1b brief: review fixes

Agreed by Caleb 2026-12-25 after grading Stage 1 ("dps1a confirmed, tests should be held to module
boundaries yes, go for follow up run"). Written by Wintermute. Read first: this brief, spec
section 11a.4-5, 11b.1 and the 2026-12-25 "Stage 1 review" entry in section 14 (both changed in
the commit that adds this file). Stage 1 brief `docs/briefs/stage-1.md` still applies in full.

Branch: continue on `stage-1-skeleton`. First merge `main` into it (`git merge main`, no rebase:
your commits stay as they are). Never commit to `main`, never push. Budget: about 30 minutes.

## Decisions you asked for

- DP-S1-a: confirmed as you built it (sequence for refs; dump renumbers refs in creation order).
- DP-S1-b: confirmed as you built it (as the brief says). No change.

## Fixes

1. `core.AuditEntry` gets `created_at` and `updated_at` like every other model (Stage 1 brief
   section 2: "every model"). Keep `at`. Migration included.
2. Tests obey the module boundaries (spec 11b.1, new). Remove the `tests` exemptions from the
   import-linter contracts. Every test file in a module, in `sara/demo/tests/` or anywhere under
   `sara/` uses another module only through its `api.py` or `events.py`, and only along the
   allowed dependencies of 11a.5 (`sara/demo` tests: any module's api/events). Known breaches:
   `sara/demo/tests/test_demo.py` (class_library, pricing, work_order_rules models) and
   `sara/modules/returns/tests/test_models.py` (rounds models). Where a test needs data or a check
   the api does not offer, add an api function with its own interface test (11b.2); do not
   weaken the test. Core's tests may use any core model. Tests in `tests/` at the repo root (the
   boundary test, golden tests) may import anything they need.
3. Guide text: `severity-scales.md`, `rate-card.md`, `labour-card.md` and `help-mode.md` each get
   at least 150 words of real user-guide text for the screens built in Stage 1: what the screen
   is for, each field a coordinator fills in, and one worked example with fictional values. Keep
   every existing `## ` heading (help keys depend on them); add headings if useful, then run
   `python manage.py sync_help` and `check_help`.

## Done when

- `make check` green; the boundary test from Stage 1 still fails a forbidden import; a new test
  (or contract) shows a test file importing another module's `models` fails `lint-imports`.
- Commits `stage 1b: <item> - <what>`.
- Stage page `projects/sara/stage-1` updated (decisions confirmed, fixes, results).
- Final message: last commit, `make check` summary, anything not done and why.
