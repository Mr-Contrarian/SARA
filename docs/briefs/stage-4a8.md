# Stage 4a8 brief: report layouts and asset lookup (one run, two parts)

Agreed by Caleb 2027-01-02: report columns, order and filters are data, not code ("remove as much
customer specific logic out of the code as possible into functional abstractions"); one layout per
client; client codes are not register columns; the internal asset ref is admin-only; serial and
barcode forward. Plus an asset lookup for remote support: filter site > building > room or scan a
barcode and read the location out. Base: branch `stage-4a7-combined-columns` (its last commit; not
yet merged). Branch: `stage-4a8-layouts-lookup`. Spec: 10 (reports, data sources), 11a, 16 (this is
the first part of the Report Builder). Fictional data only in tests and golden files. Scenario
steps 26 and 27.

Loop link: a coordinator shapes each client's reports on screen (columns, order, labels, filters,
sort, grouping), the same layout drives screen, Excel and PDF, and the lookup answers "where is
this device" in one step.

## Part A. Report layouts

1. One column system. A layout column is the same thing as a customer template column from 4a3 and
   4a7 (source key from the same catalogue `sources_for(kind)`, label, output type, join rules,
   combined parts). Reuse the model, editor and combine code; do not build a second column system.
   A layout is a customer template with no uploaded workbook (a "SARA layout"), or a sibling model
   sharing the column model: take the simpler one and record why. No import-linter contract
   loosened; reports reach layouts and rows through `customer_reports.api`.
2. Layouts for the four fixed reports: Asset Register, Defect Report, Service summary, Assurance
   (billing stays as it is). Each has: ordered columns, optional heading per column, sort (up to
   three columns, each up or down), group by (none or one column, with a group heading row and
   count), and which filters the report offers (from a list per kind: site, each location level by
   the site's own level names, class group, class, status, barcode present, make, model, any field
   with a value list, and the report's own existing filters). Filter values stay in the URL as now.
3. One layout per client per report, plus any number of copies saved under a new name ("Save as
   new report"); copies appear in the Reports list for that client. Admin and Coordinator edit;
   others use. Audience rules stay: internal fields never show in the customer view whatever the
   layout says.
4. Default layouts are created for each existing client by a data migration and for new clients
   on creation. The default Asset Register is: Location (path), Class, Description, Barcode,
   Serial, Make, Model, Status, Last serviced, Work orders, then the remaining customer fields in
   field order with the service tag last. Not in the default: client group code, client class
   code (they stay available as sources for customer templates and billing) and the internal asset
   ref. The internal asset ref is a source only Admins can add or see. The other three defaults
   match today's columns less the same removals. Show the default register columns in the Report.
5. Rendering. Screen: the table scrolls sideways inside the page (never widens the page), header
   row and first column stay visible while scrolling; 100 rows a page as now; an 853-asset site
   renders in under 1 s (query-budget test). Excel and PDF follow the layout (PDF where the report
   already offers it, otherwise add it with reportlab, no new dependency).
6. Layout editor on the report page (Edit layout, for Admin and Coordinator): the 4a7 column
   editor plus sort, group by and filter choices, live preview of the first rows with the current
   filters, Reset to default. Saving validates every source against the kind.
7. Field order: the Fields screen in Setup lets the order be set as a distinct sequence (move
   up/down, or drag if already present); existing tied order numbers are renumbered once by a
   migration keeping today's shown order. Record in the Report where field order is still used
   (record screens, round workbooks) so nothing changes there unexpectedly.
8. Layouts travel in the 4d client setup package (layer 2 section, round trip all `same`).
9. Remove the fixed column lists from `reports/data.py`; every report builds its columns from its
   layout. List any fixed presentation left in the reports module with a one-line reason.

## Part B. Asset lookup

1. A menu entry Asset lookup (all roles that can view assets; Viewers see customer fields only).
   Works on a phone-width screen.
2. Find: one box that takes a typed or scanned value (scanners type then Enter) and matches exactly
   on barcode, then site asset ref, serial and client asset ID (the field roles); one match opens
   its card, several show a short pick list, none says so with the value shown. Or: linked filters
   site > each location level by the site's own level names > class, each list showing only values
   under the choice above, results as a short list (location, class, description, barcode).
3. Card: location in large text (site and each level with its level name), then the fields of the
   client's "Asset lookup" layout (a layout of the asset register kind, default: Class,
   Description, Barcode, Serial, Make, Model, IP/SYS and MAC style fields if present, Condition,
   Status), then open defects (severity, description, raised), last serviced (date, result, work
   orders) and a link to the full asset record. Copy location button.
4. Response under 0.3 s for a barcode find on the 853-asset scenario size (test).

## Tests and finish

1. Part A: each report from its default layout matches today's output less the agreed removals
   (golden files change only for that, each diff explained in the commit); editing columns, order,
   labels, sort, group by and filters changes screen, Excel and PDF alike; copy as new report;
   customer view hides internal fields even when the layout lists them; internal asset ref hidden
   from non-Admins; package round trip; horizontal scroll container present; query budget.
2. Part B: each find route, several matches, none, linked filters narrow correctly, card contents,
   Viewer sees customer fields only, timing.
3. Scenario step 26 (`test_26_report_layouts`): edit the scenario client's register layout, export
   Excel, check columns. Step 27 (`test_27_asset_lookup`): find a scenario asset by barcode and by
   site > building > room, check the card's location text.
4. Commits: A1-A3, A4-A6, A7-A9, B, tests and guide; one commit each with its tests.
5. `make check` green (`-n auto`), coverage floors held, `lint-imports` (no contract loosened),
   `check_help` (guide: report layouts, asset lookup), `makemigrations --check` clean.
