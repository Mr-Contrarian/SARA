# Customer templates

## Overview

A customer template is the customer's own Excel file, kept in SARA so a report can be written into it in the customer's layout. You upload the .xlsx file once per customer and report type, say which SARA value goes in which column, and fill it from the report screens. Macro workbooks (.xlsm) are not supported.

Open Setup > Customer templates (Coordinator and Admin).

## Upload and choose the sheet

Choose Upload template, pick the client, give the template a name, choose the kind of report and attach the file. SARA keeps the file as the customer sent it. Blank the customer's example data first, leaving the headings, formulas, dropdowns and formatting. On the template screen choose the sheet to fill and the first data row (the row under the headings; 2 or more).

## Map the columns

The Columns panel lists every column from A to the last heading, with the heading read from the file. For each column choose a source, or type fixed text (not both), and an output type. A value map turns SARA's value into the customer's word: one pair per line, written SARA value = customer word. Number writes a number when the value is one; Date writes an Excel date so the template's own date format applies. A column with a formula in the first data row shows Formula (kept): SARA never writes it. A column left on (SARA writes nothing) is not touched. For the location path you can choose whether the site name is included and the separators.

## Header cells

Header cells are single cells above the table, such as the job title or visit date. Add a row at the foot with the cell (for example B4), a source or fixed text, and a type. When the rows hold more than one different value, the header reads Various.

## Replace, copy and preview

Replace file uploads the customer's new version: the version number goes up by one, mappings stay by column letter and the headings are read again. Copy to client copies the template and its mappings. Deactivate hides it from the report screens. Preview fills from a round, site or filter you choose and downloads the file.

## Fill a template from a report

Each report page (Assurance, Defect, Billing and Asset Register) has a Customer template link that carries the report's current round, site or filters to the fill screen. Choose one of the client's active templates of that kind and download the file. SARA writes only the cells you mapped, and copies the formulas, formatting, dropdowns and table of the customer's file down to the new rows; if the template has content below the data area it refuses and tells you which row to move. After the download the screen shows a fill report: rows written, anything left blank, numbers that did not parse and characters that were dropped. Billing templates need billing access. A billing column's quantity source is `qty`; the other billing sources are the contract number, client and contractor work orders, asset ref, class, frequency, description, unit price, line total and kind.

## Quote template

A Quote template (kind Quote) puts one quote on the customer's own quote sheet, one row per defect on the quote, in the order the defects were added. Open the quote and use its customer template link; a draft quote fills as a Preview only. Map the columns to the Quote sources: SOR code, description and rate applied (the remedial line total), labour hours and the hours-weighted labour rate, material quantity and unit cost, parts description, equipment hire, when the work can be completed, and the defect total; header cells can take the quote number, client reference, issue date and totals. Where a defect has labour at different rates, or several part lines, the row shows the weighted rate or the summed part price with quantity 1, and the fill report says so. Leave the customer's formula columns (for example Total Labour or Total Cost in an Excel table) unmapped: SARA copies them down and resizes the table.

## Service summary template

A Service summary template is filled for one round (an approved or closed round) and does not need billing access. It has one row per client work order, subsystem, class and frequency of that round, as in the Service summary report, with the serviced, passed, failed and not tested counts; there are no total rows. Its sources are the site code and name, client work order, subsystem, class, frequency, serviced, passed, failed, not tested, contract number and name, and round period.

## Billing summary and path separators

A Billing summary template is filled for one round and, like a billing template, needs billing access. It has one row per client work order, subsystem, class, frequency, variant, unit price and SOR code, with the number of assets (count), the unit price and the total (count x unit price); lump sums are not in it. Its sources are the contract number, client and contractor work orders, subsystem, class, frequency, variant, SOR code, rate description, count, unit price and total; the header cell `total` is the sum of the rows. A location path column has a separator for each level: leave a level's separator unset to use the level separator, or clear it to join that level with nothing (for example a room joined to its area with a space). A level that holds only the gap text `-` is left out of the path with its separator.

## Blank a customer's template and use value maps

Before you upload, delete the example rows but keep the headings, formulas, dropdowns, table and formatting; do not save it as .xlsm. A value map is exact: write the SARA value on the left (for example active = In service) and any value not listed is written as SARA holds it. When a report spans several contracts, work orders or sites, a header cell mapped to that value reads Various; blank values do not count as different, and if every value is blank the cell stays empty.

## Leave out rows

Some customers do not want every asset on their handover or register. Leave out rows picks one column and a list of values; a row is left out when its cell equals one of the values (capitals and spaces do not matter). Write one value per line; write (blank) to leave out rows where the cell is empty. For example, choose Client class code and list NA and TBC to leave those assets off a round handover. The header cells (row count, Various, work orders) are worked out from the rows that are kept, and the fill report says how many rows were left out. Billing, billing summary and service summary templates are never filtered, so billing still counts every asset. Copy to client copies the filter.
