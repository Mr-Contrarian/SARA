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
