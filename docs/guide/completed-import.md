# Import a completed workbook

## Overview

A contractor sometimes returns a workbook SARA did not generate: their own spreadsheet of the work done on a round. Open the round and choose Import a completed workbook. Upload the file, say which column is which, map the result words the file uses to SARA's result values, and preview. Staging creates a return waiting for review, like any other return. Nothing is approved until you approve it.

The round must have exactly one copy (planned and allocated first). Rows are matched to assets by the site asset ref column. A row with no match becomes a new asset for review.

## Map the columns

Choose the date serviced, initials for rows with none, and what each column is. The column that holds the site asset ref is mapped like any other (pick the Site asset ref field); it matches rows to assets. The choices are grouped: round results (result, initials, date, notes, defect columns) first, then register details, which are compared with the register and need your accept to change. On a new mapping, a heading that is the same as a target's name is picked for you. Ignored columns are hidden; untick Hide ignored columns and press Apply to show them. Every distinct result value in the file must be mapped before you can preview. Give the mapping a name to reuse it for that client's next file.

## Import work order numbers

On a round, choose Import numbers. Upload the sheet and choose the subsystem, frequency, client WO and (optionally) contractor WO columns. The preview shows each line and the rule it matches; lines with no rule stop the save. Numbers are fixed once a return is approved.
