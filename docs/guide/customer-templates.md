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

Before you upload, delete the example rows but keep the headings, formulas, dropdowns, table and formatting; do not save it as .xlsm. A value map is exact: write the SARA value on the left (for example active = In service) and any value not listed is written as SARA holds it. When a report spans several contracts, work orders or sites, a header cell mapped to that value reads Various (the work orders header lists the numbers instead); blank values do not count as different, and if every value is blank the cell stays empty.

## Leave out rows

Some customers do not want every asset on their handover or register. Leave out rows picks one column and a list of values; a row is left out when its cell equals one of the values (capitals and spaces do not matter). Write one value per line; write (blank) to leave out rows where the cell is empty. For example, choose Client class code and list NA and TBC to leave those assets off a round handover. The header cells (row count, Various, work orders) are worked out from the rows that are kept, and the fill report says how many rows were left out. Billing, billing summary and service summary templates are never filtered, so billing still counts every asset. Copy to client copies the filter.

## Lists, Join with and combined columns

Some sources hold several values: work orders (the client work order numbers only), technician names, frequencies. SARA hands the template the plain list, and the column's own settings say how it is written. Join with is the text between items (blank means `; `), Skip blanks leaves out empty items, and Remove repeats keeps the first of equal items. Both ticks start on. So a work orders column fills `WA14428316; WA14428296`. On a location path column, Join with, when you type one, is the text between levels.

Choose Combine... under a column's source (or on a header cell) to build one cell from several parts. Each part is a source, or fixed text, with optional text before and after it. Move parts up and down, remove them, and choose Join parts with (the text between parts, blank means `; `). Skip blanks leaves out a blank part together with its before and after text, so there is no doubled separator. A list-valued source in a part is joined with the part's own Join list with. A combined column is text only; the preview shows the first three rows of the scope you choose. Saving checks every source against the template's kind. Clear all the parts and save to make the column ordinary again.

Examples: a location description is the parts Site name, Level 1, Level 2, Level 3 and Level 4 joined with ` / `. Labelled work orders are Work order 3M with `3M: ` before it and Work order 6M with `6M: ` before it, joined with `; `. Class and description is Class, then Description with ` - ` before it.

## Report layouts

The Asset Register, Defect Report, Service summary and Assurance Report each show the columns of a layout, one per client. A layout is a customer template with no workbook: its columns use the same sources, headings, Output, Join list with, Skip blanks and Remove repeats as a template column, and the page, the Excel export and the PDF all follow it. Every client starts with a default layout for each report. Open a report, choose the site or round, and press Edit layout (Admin and Coordinator).

On the editor, each row is one column: choose its source, give it a heading (blank shows the source's name), and move it up, down or remove it. Add column adds a row. Sort takes up to three columns, each smallest or largest first. Group by puts a heading row with the row count above each group. Filters the report offers chooses which filter boxes show on the report page. Preview shows the first rows for the filters of the report page you came from. Save checks every source; a refused column says why beside it and nothing is saved. Reset to default puts the shipped columns back. Save as new report copies the layout under a new name; the copy then appears in the Layout box of that report for that client.

The customer view never shows an internal field, whatever a layout lists. The internal asset ref can only be added, and only seen, by an Admin. Client group code and client class code are not in the default Asset Register; add them as columns if a customer wants them. Layouts travel with the client in a client setup package.
