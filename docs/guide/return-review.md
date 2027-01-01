# Return Review

## Overview

Return Review is where a technician's filled-in workbook comes back into SARA. You upload the file, SARA checks every row against the copy it was issued from and lists anything that needs a decision, and nothing reaches the asset register, the results or the defects until you approve. Open Returns from the menu to see every return with its round, copy, who uploaded it, how many exceptions are left and its status: staged (waiting for review), approved or rejected. A return page shows a summary, the exceptions to resolve, the new assets, changes, results and defects it would write, the assets not reported, and its history. Return Review is an internal screen: technician notes and estimates are shown here.

## Uploading a return

Choose Upload return on the Returns screen, pick the copy and choose the workbook file. Only copies that are issued or returned and have a generated workbook can be chosen. If the file is refused, the reason is shown on the form and nothing is saved. A copy can have only one return waiting for review at a time: approve or reject the staged return before uploading another for the same copy. Uploading stages the return and opens its page.

## Checks on upload

SARA refuses a file that is not a SARA round workbook, a workbook of another format, a workbook of another copy or round, an old version of the copy, a workbook whose Meta sheet or hidden columns were altered, and a copy that is void or already imported. After these checks every row is read. A row with no changes and no result is ignored. A row whose values changed from the issued workbook, or that has a result, is evaluated, and anything wrong with it becomes an exception. Values you changed in SARA after the workbook was generated are never reverted by a cell the technician did not edit.

## Exceptions

Each exception names the sheet and row and says what is wrong. Every exception must be resolved before approval. Skip row means nothing from that row is written, and an existing asset on it counts as not reported. Accept keeps the row and records the decision. Use choice (pick) lets you choose the correct value from a list.

Unknown asset: the asset is not on this copy; skip the row. Duplicate row: the asset appears twice; the second row is ignored unless you accept it instead. Read-only changed: the technician changed a read-only value; accepting confirms it is not applied. Bad value: a value is not valid for its field, such as a result not in the list, an unreadable date, a severity not on the scale, or a barcode used by another asset; skip the row. New location: the location named is not in the register; accept creates it, pick uses an existing location, skip row drops the row. Unknown class: the class text is not a class of the sheet's subsystem; pick the right class or skip the row. Class changed: accept moves the asset to the new class. Unknown manufacturer: pick the right manufacturer; the written text is kept as an alias. Missing required: a required value is blank; skip the row. Unknown initials: the initials are not all technicians; accept keeps the text as written and links only the known technicians. Defect on pass: a defect is described but the result is not a fail; accept raises the defect anyway. Parent unresolved: the parent barcode is not a container on the site; accept leaves the asset with no parent. Child elsewhere: the asset is not at its parent's location; accept. Container has children: a removed container still has active assets inside; accept clears their parent link. Duplicate value: the same unique value is on two rows; skip the second. No result: values were changed but no result was given; accept applies the changes and the asset stays not reported. No work order: no single work order rule covers a frequency; accept records the result without a work order for it. Not billable: the matching rule is not billable; accept. Missing required also covers a failed or accepted-defect row with no labour: Labour required is required, or set Needs inspection to Yes. A Needs inspection value on a row with no defect is ignored.

## Approving

Approve is refused while any exception is unresolved and shows how many are left. Approval is one all-or-nothing step: accepted new locations are created, new assets are added with their asset refs, changes are applied, results are recorded, work orders are created for the highest matching frequency of each result, defects are raised (marked as needing inspection when the technician said Yes), billing lines are written (see the billing page), removed assets are marked removed, and the copy becomes imported. Approval checks the return again first, so a rate added since is picked up. When every copy of the round is imported, the round is approved. Everything is recorded in the audit log under your name.

## Rejecting and re-uploading

Reject asks for confirmation, then discards the staged return and writes nothing. The copy goes back to issued at the same version, so the technician can fix the same file and you can upload it again. If no other copy of the round is waiting, the round returns to issued.

## Not reported assets

The Not reported panel lists every asset on the copy that has no result in this return: rows the technician left alone, rows you skipped, and rows with changes but no result. They keep their last recorded state and stay due until a later return reports them.

## Locations found on site

A technician may type a room that SARA does not have. The workbook warns but accepts it: the location cells show the message "This location is not in SARA yet. Choose Yes to keep it; the coordinator confirms new locations on import." On import each such row becomes a New location exception. Accept creates the location (once, however many rows name it); pick uses an existing location; skip row drops the row. If the asset is inside a container that is at a different location, a Child elsewhere exception follows once the new location is accepted.

## Fixing many at once

Several rows often carry the same problem: one misspelt manufacturer on twelve rows, one new room on twenty. Where other unresolved exceptions of the same return have the same kind and the same text (after the sheet and row), the buttons show a box "Also apply to N like this". Tick it and the same decision is applied to all of them; a pick is applied only where the picked value is a valid choice for that exception. Skip row is never applied to similar exceptions, and exceptions on skipped rows, on other returns, or already resolved are left alone. After the decisions are written the return is checked once, so exceptions that the decision raises or clears appear or go in one step.

Accept routine exceptions (N) accepts, in one pass, every open exception of five kinds: Read-only changed, New location, Unknown initials, Child elsewhere and No result. These are routine because accepting them records what the technician did and writes nothing unexpected. Every other kind needs a decision of its own, because accepting it changes the register or the billing, or because the right answer depends on the row: Class changed, Defect on pass, Parent unresolved, Container has children, No work order, Not billable, and anything later stages add. The button shows the count per kind and asks for confirmation. Routine exceptions raised by the check that follows (for example Child elsewhere after a location is accepted) stay open; the button shows them again.

## Sending a return back

Send back to technician (Coordinator and Admin) rejects the return and returns the technician's own file, marked. The copy goes back to issued at the same version, exactly as for Reject. The marked file differs from the uploaded one only in formatting and comments: every cell value, the Meta sheet, protection, validations and hidden sheets are untouched. Each cell an open exception is about is filled light amber and carries a comment from SARA with the exception text; several exceptions on one cell share one comment, one per line. Exceptions on skipped rows are not marked, and sending back with no open exceptions marks nothing. Download the marked workbook on the return's screen (Viewer may download); the file is named after the uploaded file with `_sent-back` added.

Marks from an earlier send back are cleared first: comments from SARA are removed and fills go back to those of the issued workbook, so a cell that is now fine loses its mark. Upload the marked file again as usual; fills and comments are ignored on import. Resolutions made on the earlier return are not carried into the new one.

The cell marked for each exception: Unknown initials, the initials cell; Bad value, the column with the bad value; New location, the deepest location level typed; Unknown manufacturer, the manufacturer cell; Missing required, the missing column; Unknown class and Class changed, the class cell; Read-only changed, the read-only cell; Duplicate value, the duplicated cell; Defect on pass, the defect description; Parent unresolved and Child elsewhere, the parent barcode; any exception about the whole row (Unknown asset, Duplicate row, No result, No work order, Not billable, Container has children), the first visible column, the class or description cell at the left of the row.

## Fix a row on the review page

A coordinator can correct a staged return on its own page without touching the workbook. Only open Missing required and Bad value exceptions on a copy column, and failed rows with an open exception, can be fixed this way; to change anything else, skip the row or reject and upload again.

Missing values and picking a valid value: a Missing required or Bad value exception shows a form in its Actions cell with one input for the column. A column that takes a list (Result, Defect severity on the contract's scale, or a list field) shows a select of the current values; any other column is a text box. Choose or type the value and choose Save value. A value the import would refuse (a number column given text, a date that is not a date, a value not in the list) is not saved and the reason is shown at the top of the page. The message Saved: N row(s) changed. confirms the change and the return is checked again at once, so the exception goes. A Labour required exception names two columns, Labour required and Needs inspection; fill in at least one. When other open exceptions of the same kind and text exist, tick Also apply to N like this to write the same value to all of them in one step; skipped rows are left alone.

Change to no access: a row whose result is Fail - defect raised and that has an open exception shows the button Change to no access. It sets the result to Not tested - no access, adds the defect description to the technician notes (after a semicolon when notes already exist) and clears the defect columns: description, severity, material, labour, plant and needs inspection. Tick Also apply to N like this to change every failed row with the same defect description (capitals and spaces are ignored), for example a dozen rows that say the cell could not be reached. Any other row is refused with Only a failed row can be changed to no access.

Where the history shows: every change is written to the audit log under your name, and the History panel lists each as Row N: column 'old value' -> 'new value', with (blank) for no value. The cells as first staged stay recoverable from the audit log. Nothing can be corrected once the return is approved or rejected.
