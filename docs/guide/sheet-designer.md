# Sheet Designer

## Overview

A sheet template decides which columns the technician sees on every subsystem sheet of a round workbook, in which order, with which label, and which ones are required. Each contract has one active template. If a contract has none, the first time a workbook is generated a template called Default is created with the core columns and every active field in the field library, and made active. Templates are edited in the admin under Sheet templates, with the fields shown as rows on the template.

## Columns

There are 13 core columns: level 1, level 2, level 3, level 4, subsystem, asset class, parent barcode, rate variant, result, defect description, defect severity, tech initials and date serviced. Every active field in the field library can also be a column. The Default template puts the first seven core columns first, then the library fields in library order, then the other six core columns.

A template row has a column key, a label, an order number, and hidden, required and read-only flags. A blank label uses the default: the site's own name for the level (levels 1 to 4) or the field's label from the library. Required columns get a star after the label. The key behind a column never changes, which is how returned workbooks are read back.

## Columns from the field library

A library field column appears on a subsystem sheet only when an asset on that sheet is of a class the field applies to, and the cell is locked on rows where it does not apply.

## Location levels

A level column appears only when the site has named that level; levels are named left to right with no gaps. Hiding a level hides every level below it.

## Columns that cannot be hidden or read-only

Level 1, subsystem, asset class and result can never be hidden, and an active template must have a visible row for each. Result, defect description, defect severity, tech initials and date serviced can never be read-only. Saving a row that breaks a rule is refused with a message saying so. Retired library fields keep working in templates that already use them.

## Parent barcode column

Parent barcode names the cabinet, rack or panel an asset sits in, pre-filled from the register. The dropdown lists the containers on the site, but typing a barcode that is not listed is accepted with a warning, so a container missing from the register can be recorded.

## Dropdowns, filters and locked cells

Levels, asset class, library list fields, result, defect severity and tech initials are dropdowns. Date columns accept dates only and show as yyyy-mm-dd. Row 2 has filter buttons over every column and all data rows, so a technician can show one location or find a container's barcode; sorting is allowed. Rows 1 and 2, the asset ref and checksum columns and the subsystem column are locked, as is everything below the last row. Read-only template columns are locked on rows that hold a register asset. The 50 blank rows at the bottom of each sheet are for assets found on site that are not yet in the register.

Workbooks carry sara_format 2. A copy generated before this upgrade is regenerated as format 2 the next time it is generated.

## Versions

A template has a version number that is written into each workbook. Change the version when you change the fields in a way that matters for returned workbooks, and keep only one template active per contract.
