# Reports

## Overview

Reports turn the register, the returns and the billing lines into pages you can read, print and export. Open Reports in the menu to see the reports you may use: Asset Register, Assurance Report, Defect Report and Service summary (Viewer, Coordinator and Admin), and Billing Report (Coordinator and Admin). A report whose data is not set up on this system is not listed, and its address shows a "not found" page. Each report has a filter form: choose the filters, then Show. A report that needs a site or a round shows nothing until you choose one.

## Asset Register

One row per asset on the site you choose: asset reference, location, subsystem, class, status, the date of the latest service result, the client asset ID and the client class and group codes, the client work order for each frequency a work order rule covers the asset on today's date (shown as "12M: client WO"), then every active field as a column in field order. Filters: site (required), the site's location levels, class group and status.

## Assurance Report

For one round: per site and subsystem, how many assets were due (assets on the round's copies covered by a work order rule for a frequency of the round), how many were serviced (Pass or Fail), how many were not tested (no access and other, counted separately), how many are not reported (due, with no result), and the coverage percentage, serviced divided by due to one decimal, or "-" when nothing was due. Group by date serviced or by technician initials to see a row for each date or each set of initials under every subsystem. A result with two sets of initials, written "AB/CD", counts under each of them, and once in the subsystem total. The assets not reported are listed below the table.

## Defect Report

For one site, across every contract of its client: priority (the severity's rank), severity, contract, description, asset reference, location, status, whether it needs inspection, the round and the date raised, sorted by priority and then by location. Filters: site (required), contract, class group, building, status (open by default) and priority (All, 1 only, 1 to 2, 1 to 3, 1 to 4). The heading lists the filters, and print and Excel use the same ones. The internal view adds the material, labour and plant required. Technician notes never appear in any view.

## Billing Report

For one round (Coordinator and Admin): per work order, with its client and contractor numbers and frequency, the asset lines (asset reference, class, variant, unit price, total) and a subtotal; lump sums with the results linked to them listed underneath at 0.00; then the report subtotal, GST and total. While the round is not approved a banner says how many copies are not imported yet. An Exceptions section lists what was not billed and why: results with no rate (see Billing, Results with no rate, and the Price again button), results linked to a rule that is not billable, results accepted without a work order, and fixed-amount rules with no results. See the billing page for how lines are written.

## Service summary

For one client (required): how many assets were serviced, passed, failed and not tested, per site, client work order, subsystem, class and frequency, with a total row for each site and a grand total at the end. Filters: client, contract, sites (none chosen means all of the client's sites) and date from and to, which are matched on the date serviced of each result (a result with no date is left out once either date is given). Serviced is Pass plus Fail - defect raised; passed and failed are those two; not tested is Not tested - no access plus Not tested - other. Removed assets and new-asset results are not counted. A result serviced under two frequencies is counted once under each frequency, with that frequency's work order, so the grand total can be larger than the number of assets. The work order is the number held on the round (see Round generator, Work order numbers); a result with no work order is listed under `(no work order)` with frequency `-`. Rows are sorted by site, client work order, subsystem, class and frequency length. Export to Excel gives the same rows. A customer template of the kind Service summary is filled for one round, from the Customer template screen, with one row per line of the report; its sources are the site, client work order, subsystem, class, frequency, the four counts, contract and round period.

## Internal and customer view

Every report has a View choice, Internal or Customer. Coordinator and Admin start in Internal; Viewer always sees Customer. The Customer view leaves out fields marked internal, technician notes and the defect estimates (material, labour and plant). Whether a defect needs inspection is shown to the customer. The Excel export follows the view you have chosen.

## Printing to PDF

Use the browser's Print command on the report page, then choose Save as PDF. The menu, buttons and filters are left out, the page is set to A4 landscape and the table header repeats on every page.

## Excel export

Export to Excel gives a workbook with the same rows and columns as the page for the filters and view you have chosen. Money is stored as numbers and shown with two decimals.

## Filter the asset register

The Asset Register report also filters by class, barcode (has one or blank), make, model and a free Find box (asset ref, site asset ref, description or serial). Make, model and Find match part of the text and ignore capitals; the filters combine, so each one narrows the list further. The Excel export and the Customer template button carry the same filters, so the filled customer workbook has the same rows as the page.

## Asset lookup

Asset lookup, in the Reports menu, finds one asset fast and shows its card. It is for anyone who can view assets and works on a phone-width screen; a Viewer sees customer fields only.

To find an asset, type or scan a value into the box and press Enter. It matches exactly, ignoring capitals, on barcode first, then site asset ref, serial and client asset ID. One match opens its card; several show a short list to pick from; none says so and shows the value you typed. Or use the linked lists: choose a site, then each location level by the site's own level names, then a class. Each list shows only values under the choice above it, and the matching assets appear as a short list of location, class, description and barcode (the first 50; narrow the lists to see the rest).

The card shows the location in large text (the site, then each level with its level name) with a Copy location button, then the fields of the client's Asset lookup layout, the asset's open defects (severity, description, date raised), when it was last serviced with the result and its work orders, and a link to the full asset record (Coordinator and Admin). The Asset lookup layout is edited like any report layout (see Customer templates, Report layouts); the default shows Class, Description, Barcode, Serial, Make, Model, IP, SYS and MAC style fields if present, Condition and Status.
