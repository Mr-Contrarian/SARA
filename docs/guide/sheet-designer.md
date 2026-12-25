# Sheet Designer

## Overview

A sheet template decides which columns the technician sees on every subsystem sheet of a round workbook, in which order, with which label, and which ones are required. Each contract has one active template. If a contract has none, the first time a workbook is generated a template called Default is created with every field in the catalogue, in catalogue order, and made active. Templates are edited in the admin under Sheet templates, with the fields shown as rows on the template.

## Fields

The catalogue has 18 fixed fields: building, level, area, subsystem, asset class, description, manufacturer, model, serial, barcode, rate variant, result, condition, defect description, defect severity, notes, tech initials and date serviced. A template field has a label, an order number, a hidden flag and a required flag. Required fields get a star after the label in the column heading. The label is only what the technician reads; the key behind it never changes, which is how returned workbooks are read back.

## Fields that cannot be hidden

Building, subsystem, asset class and result can never be hidden. Saving a field with one of these keys marked hidden is refused with the message that the field cannot be hidden. A catalogue key that has no row in the template counts as hidden, so an active template must have a visible row for each of the four. Generating a workbook with a template that lacks one is refused for the same reason.

## Dropdowns and locked cells

Building, level, area, asset class, manufacturer, result, condition, defect severity and tech initials are dropdowns, and level and area follow the chosen building. Date serviced accepts dates only. Rows 1 and 2, the asset ref and checksum columns, and the subsystem column are locked, as is everything below the last row. The 50 blank rows at the bottom of each sheet are for assets found on site that are not yet in the register.

## Versions

A template has a version number that is written into each workbook. Change the version when you change the fields in a way that matters for returned workbooks, and keep only one template active per contract.
