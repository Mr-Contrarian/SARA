# Stage 4a10 brief: query fixes (one short run)

Agreed by Caleb 2027-01-02 ("go ahead with the fixes"). Found grading 4a8 and 4a9 on scenario-size
data (853 assets at one site): some screens run a query per row, so they slow down as sites are
added. No behaviour or output changes. Base: main (4e94b5a). Branch: `stage-4a10-query-fixes`.
Fictional data only. No new scenario step.

Measured (853 assets, one site):
- Capture next visit: 567 queries, 540 of them the same `Field role/key` lookup
  (`core/capture_views.py` calls `fields.role_keys()` once per asset, around line 74).
- Asset Register: 122 queries, 52 of them `AssetClass` loads (class path per row).
- Defect Report: 69 queries, 13 of them `AssetClass` loads.

## Work

1. Capture next visit: look up role keys once per request (or reuse `capture.Rules.role_key`).
2. Asset Register and Defect Report: load the class tree once per request (the rows already know
   their class id) rather than walking parents per row. Keep the register's 4a8 output identical.
3. One guard for every list screen and report: a shared test helper that renders the screen with
   N and then 3N assets (and defects where the screen lists defects) and asserts the query count
   does not grow. Apply it to Capture next visit, Asset Register, Defect Report, Service summary,
   Assurance, Billing, Asset lookup (filter list and card), Assets, and the Home page. Fix any
   other screen it catches the same way and list them in the Report.
4. Tighten the 4a8 register budget (at most 120 queries) to the real number found after the fix
   plus a small margin, and add the same kind of budget for Capture next visit.

## Finish

1. Commits: 1-2 fixes, 3-4 guard and budgets; one commit each with its tests.
2. `make check` green (`-n auto`), coverage floors held, `lint-imports` (no contract loosened),
   `check_help`, `makemigrations --check` clean. Golden files do not change.
