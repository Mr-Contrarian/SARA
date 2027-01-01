# Stage 4c-2 brief: quotes on the customer's defect template, client asset ID import, 4c fixes

Agreed by Caleb 2027-01-02 (plan reorganised to strengthen the contractor-for-FM workflow): "I want
to use the PFM defect report" for quotes (the customer's own defect report with its cost columns is
the quote the FM company receives); "MAS asset ID is being fed back to us after we return the asset
register report so we will need a way to add that against both barcode or my site asset ref
number". Stage page: `projects/sara/stage-4c-2`. Base: branch `stage-4c-quotes` (5300990, not yet
merged). Branch: `stage-4c-2-customer-quotes`. Spec: 8c, 10 (report data sources), 11a rules 5 and
7, 13 stages 4a3, 4a5-2, 4c. Fictional data only in tests and golden files.

Loop link: defects -> quote -> the customer's defect template with the quoted costs, sent to the FM
company; and the FM company's returned register -> the client asset IDs on SARA's assets, so every
later report carries them. Scenario steps: 22 and 23 (new).

## 1. Quote fill of a customer defect template (customer_reports, quotes)

The customer's defect sheet (shape used by real customers): one row per defect with asset columns
(client asset ID, site asset ref, barcode, description, make, model, location), fault,
rectification, severity, category, then cost input columns: SOR code, SOR description, SOR rate
applied, labour hours, labour rate per hour, material quantity, material unit cost, equipment hire,
comments, "when can work be completed", and formula columns (total labour, total material, total
cost) that SARA never writes (4a3 rule). Header cells: work order, date, contract, site.

1. New template kind `quote` (label `Quote (defect rows with costs)`). Scope: one quote. Rows: one
   per defect on the quote, in the quote's defect order; the asset and defect sources are the same
   as the `defects` kind (reuse them; row filters as 4a5-1b apply).
2. New per-row sources from the quote's lines for that defect, worked out by quotes (never by
   customer_reports):
   - `quote_labour_hours` (sum of the defect's labour line hours as charged, i.e. after minimum
     charge), `quote_labour_rate` (the hourly rate; when the defect's labour lines have different
     rates, the hours-weighted rate rounded to cents, and the fill report notes the row),
     `quote_labour_total`.
   - `quote_material_qty` and `quote_material_unit_cost` (part lines, unit cost after markup;
     several part lines give qty 1 and the summed price as unit cost, noted in the fill report),
     `quote_material_total`, `quote_parts_description` (the part descriptions joined with "; ").
   - `quote_sor_code`, `quote_sor_description`, `quote_sor_rate` (remedial rate-line lines: code,
     description and unit price x qty; several remedial lines: codes and descriptions joined,
     rate summed, noted).
   - `quote_hire` (new line kind `hire`, below), `quote_defect_total` (the defect's lines summed),
     `quote_when` (below), `quote_notes`.
   - Header sources: `quote_number`, `quote_client_ref`, `quote_issued_on`, `quote_valid_until`,
     `quote_total_ex_gst`, `quote_gst`, `quote_total`, plus the existing contract and site names.
3. Quote lines gain kind `hire` (equipment or plant hire: description, cost, qty; price = cost x
   qty, no markup unless the contract's parts markup is set to apply to hire: add a contract flag
   `markup_on_hire`, default off). Each quote defect gains optional `when_completed` text (e.g.
   "Next quarterly visit") and the technician's plant estimate is shown beside it as a hint.
4. Boundaries: customer_reports gets the quote rows through a data source that quotes registers
   in the registry (spec 10 "report data sources", 11a rule 7), not by importing quotes; no
   import-linter contract is loosened. Quotes stays imported only by reports.
5. Fill from the quote record: `Fill customer template` lists the client's `quote` templates
   (like the round and report screens do); the fill is recorded as today with its fill report.
   Only issued, approved or draft quotes marked `Preview` may be filled; a draft fill is named
   `DRAFT` in the file name.
6. The customer PDF and Excel of 4c stay; their defect groups gain the client asset ID, the site
   asset ref and the barcode where set (Caleb 2027-01-02; the 4c PDF showed none of them).

## 2. Client asset ID import (reference_import)

The FM company returns the asset register with its own asset IDs filled in.

1. Same pattern as the 4a5-2 imports: upload (.xlsx/.xlsm), sheet, heading row, map columns once
   per client (saved): `Client asset ID` (required), `Barcode` (optional), `Site asset ref`
   (optional; at least one of the two), `Site` (optional: code or name; otherwise one site is
   chosen on the screen).
2. Matching per row: barcode first (unique per client, spec 5a), then the site asset ref (unique per
   site). When both are given and point at different assets the row is a conflict. Blank client
   asset ID rows are skipped silently (counted).
3. Preview: will set (asset had none), same (already that ID), will change (asset has a different
   ID: old -> new, unticked by default, tick per row or all), not found (no asset with that barcode
   or ref), conflict (barcode and ref disagree), duplicate (the same client asset ID on two rows of
   the file, or already held by another asset of the client: refused). Each with its row number
   and the asset ref.
4. Apply writes the ready-made `client_asset_id` field through core (the field role lookup, as
   register import does), in one transaction, audited per asset through the usual field-value
   audit; nothing else on the asset changes.
5. The client asset ID is unique per client among active assets: add the check to the core field
   save if it is missing (a refused duplicate names the other asset).
6. Boundaries: reference_import imports core (already allowed); no contract change.

## 3. Fixes from the 4c grade

1. Defect Report: a defect on a quote shows the quote number and status; the report's default
   status filter includes open, quoted and approved (rectified and closed by filter). On a real
   size copy a quoted defect disappeared from the default report.
2. `tests/test_reports.py::test_asset_register_last_serviced` failed once in a parallel run
   (passes alone). Find whether it depends on order, the clock (it ran near midnight Perth time,
   UTC+8) or shared data; fix the cause; do not add a retry.

## 4. Tests and scenario

1. Quote fill: a fictional customer defect template (cost columns and three formula columns in an
   Excel table, like the real shape above) filled from a quote with labour, part, remedial and hire
   lines on two defects: cell values match a golden file, formula columns untouched and carried
   down, the table resized; the mixed-rate and several-parts notes appear in the fill report.
2. Client ID import: each preview bucket, the unticked change, duplicates refused, conflict, the
   saved mapping reused, audit entries.
3. Scenario step 22 (`test_22_quote_on_customer_template`) and step 23
   (`test_23_client_asset_ids_returned`: the customer register export is "returned" with IDs
   added against barcode for some rows and site asset ref for others; after import the handover
   fill carries them).
4. `make check` green (`-n auto`), coverage floors held, `lint-imports` (no contract loosened),
   `check_help` (guide: quote templates, client asset ID import), `makemigrations --check` clean.
