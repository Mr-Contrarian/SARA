# Stage 4a12 brief: capture as a field setting, import screen usability, barcode substitute, approve speed (one run)

Agreed by Caleb 2027-01-02 ("go") after importing a second site's register on his own install.
Base: main (ee8ac9a). Branch: `stage-4a12-capture-import-ux`. Spec: 5a, 7, 9, 11a. Fictional data
only in tests and golden files. Scenario step 31. No behaviour may name a particular field (no
`barcode` special case in code): everything below is a setting on a field, a class code or a site.

## Part A. Capture next visit is configured, never coded

1. Setup > Fields, on each field: the existing "Capture on site when blank" gets a second choice,
   `for every class it applies to` or `only where the client class code requires it`. The second
   uses the client class code row's required ticks (barcode, make, model, serial required) for the
   field with that role; a field with no such role cannot use it (say why).
2. Capture next visit, the Home tile, the capture export and the workbook use only the flagged
   fields (A1). The class code rows' required ticks no longer put an asset on the list by
   themselves; they keep driving the customer reports' missing-details text exactly as now.
3. Blank location levels: a site setting "Capture blank location levels" on Setup > Sites, off by
   default, replaces the hard-coded rule (c) in `core/capture.py`.
4. Workbook: drop the "To capture" column. Instead, every cell of a flagged field that is blank on
   an asset that needs it is shaded and carries an Excel comment "Missing: capture on site" (the
   text comes from one setting under Setup > Company details, default as given). Level cells
   when A3 is on. Returns keep clearing captured items as today. Existing layouts lose the column
   (data migration), nothing else in them changes.
5. Migration: the fields currently flagged stay flagged with `for every class`; no other field is
   flagged by the migration. Document in the Report which flags exist after migrating a copy of
   the scenario database.

## Part B. Repeated or missing barcodes

1. Register import mapping: `repeated_barcodes` gets a third choice `leave blank` and it becomes
   the default for new mappings: a missing barcode stays blank, and in a group sharing one barcode
   the keeper keeps it and the others are left blank (no error). `substitute` stays available.
2. Setup > Register import mappings shows the choice with one line of help per option.
3. No data clean-up in code; the owner's install is cleaned by hand after the merge.

## Part C. Import screens funnel the user

1. Resolve, every table (subsystems, classes, list values, manufacturers) and Outstanding from
   import: each row shows only what its chosen action needs. Decide later: nothing else. Use
   class: subsystem then class. Create class: a name (prefilled) and a group chosen among the
   groups of a chosen subsystem (subsystem list first, then its groups; never a one-option box).
   Use subsystem / create subsystem and list values the same way. Rows keep one height.
2. Without JavaScript every input shows as today and the "Show classes" button works; with it the
   button is hidden. Fix the cause that kept it visible: `.btn, button { display: inline-block }`
   beats the `hidden` attribute. Add `[hidden] { display: none !important; }` to sara.css and a
   test that fails if any stylesheet rule can show a hidden element (grep-level is enough).
3. Manufacturers: per row a tick box "Is alias"; ticked, a second box appears listing first the
   closest spelling (edit distance, case and spaces ignored) among the other new names and the
   existing makes, then the other new names, then existing makes, in labelled groups. Unticked:
   the make is created as a new manufacturer. Without JavaScript the tick box and the box both
   show. Chains and self-aliases stay refused.
4. Preview: Import honours the "Skip rows with errors" tick box when pressed (no need to press
   Update preview first); when there are row errors and the box is not ticked, Import stays
   enabled and says on submit which rows block it. A disabled button looks disabled
   (`button:disabled` style).
5. Browser check: the project has no browser test tool; do not install one. Test the server side
   with Django's test client (the markup each action needs, `hidden` attributes, data hooks the
   script uses), and add a management command `demo_import_run` that stages a fictional run with
   one open subsystem, class, list value and two similar new manufacturers, so the grader can
   check in a real browser: no visible "Show classes" button, Use class shows only the two
   pickers, choosing a subsystem fills the class list, Is alias shows its box with the closest
   spelling first, ticking skip and pressing Import imports. List these in the Report.

## Part D. Approve speed

1. Approving a return of about 1,400 Pass rows at one site (two frequencies, two work orders
   per row) takes 22 s on the owner's install. Profile `returns.api.approve` on a scenario-size
   fictional return, remove per-row queries (bulk create results, work orders and audit entries;
   load what the rows need once), and add a flat-query guard (4a10 helper: N and 3N rows) and a
   time budget through `tests/timing.limit`. Target: under 5 s for 1,400 rows on the Mac.
2. Report the before and after timings and query counts.

## Tests and finish

1. A: flag choices, class-code-driven flag, site level setting, capture list and Home count,
   workbook shading and comment (and no "To capture" column), returns clearing, migration.
2. B: leave blank for missing and for repeated barcodes, default for new mappings.
3. C: each table's dynamic rows (server side), hidden rule test, Is alias ordering and result,
   Preview import with the tick box only, browser smoke test.
4. D: guard and budget.
5. Scenario step 31 (`test_31_capture_flags`): a fictional site where only Barcode is flagged
   `only where required`; its capture list has just the classes that require a barcode and have
   none; the workbook's barcode cells carry the comment; a return fills two and they leave.
6. Commits: A1-A3, A4-A5, B, C1-C2, C3-C5, D, tests and guide; one commit each with its tests.
7. `make check` green (`-n auto`), coverage floors held, `lint-imports` (no contract loosened),
   `check_help` (guide: capture settings, barcode choice, import screens), `makemigrations --check`.
