# Reports

## Overview

Reports turn the register, the returns and the billing lines into pages you can read, print and export. Open Reports in the menu to see the reports you may use: Asset Register, Assurance Report and Defect Report (Viewer, Coordinator and Admin), and Billing Report (Coordinator and Admin). A report whose data is not set up on this system is not listed, and its address shows a "not found" page. Each report has a filter form: choose the filters, then Show. A report that needs a site or a round shows nothing until you choose one.

## Asset Register

One row per asset on the site you choose: asset reference, location, subsystem, class, status, the date of the latest service result, the client asset ID and the client class and group codes, the client work order for each frequency a work order rule covers the asset on today's date (shown as "12M: client WO"), then every active field as a column in field order. Filters: site (required), the site's location levels, class group and status.

## Assurance Report

For one round: per site and subsystem, how many assets were due (assets on the round's copies covered by a work order rule for a frequency of the round), how many were serviced (Pass or Fail), how many were not tested (no access and other, counted separately), how many are not reported (due, with no result), and the coverage percentage, serviced divided by due to one decimal, or "-" when nothing was due. Group by date serviced or by technician initials to see a row for each date or each set of initials under every subsystem. A result with two sets of initials, written "AB/CD", counts under each of them, and once in the subsystem total. The assets not reported are listed below the table.

## Defect Report

For one site, across every contract of its client: priority (the severity's rank), severity, contract, description, asset reference, location, status, whether it needs inspection, the round and the date raised, sorted by priority and then by location. Filters: site (required), contract, class group, building, status (open by default) and priority (All, 1 only, 1 to 2, 1 to 3, 1 to 4). The heading lists the filters, and print and Excel use the same ones. The internal view adds the material, labour and plant required. Technician notes never appear in any view.

## Billing Report

For one round (Coordinator and Admin): per work order, with its client and contractor numbers and frequency, the asset lines (asset reference, class, variant, unit price, total) and a subtotal; lump sums with the results linked to them listed underneath at 0.00; then the report subtotal, GST and total. While the round is not approved a banner says how many copies are not imported yet. An Exceptions section lists what was not billed and why: services accepted without a rate (unpriced), results linked to a rule that is not billable, results accepted without a work order, and fixed-amount rules with no results. See the billing page for how lines are written.

## Internal and customer view

Every report has a View choice, Internal or Customer. Coordinator and Admin start in Internal; Viewer always sees Customer. The Customer view leaves out fields marked internal, technician notes and the defect estimates (material, labour and plant). Whether a defect needs inspection is shown to the customer. The Excel export follows the view you have chosen.

## Printing to PDF

Use the browser's Print command on the report page, then choose Save as PDF. The menu, buttons and filters are left out, the page is set to A4 landscape and the table header repeats on every page.

## Excel export

Export to Excel gives a workbook with the same rows and columns as the page for the filters and view you have chosen. Money is stored as numbers and shown with two decimals.
