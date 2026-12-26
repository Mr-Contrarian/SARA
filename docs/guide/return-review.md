# Return Review

## Overview

Return Review is where a technician's filled-in workbook comes back into SARA. You upload the file, SARA checks every row against the copy it was issued from and lists anything that needs a decision, and nothing reaches the asset register, the results or the defects until you approve. Open Returns from the menu to see every return with its round, copy, who uploaded it, how many exceptions are left and its status: staged (waiting for review), approved or rejected. A return page shows a summary, the exceptions to resolve, the new assets, changes, results and defects it would write, the assets not reported, and its history. Return Review is an internal screen: technician notes and estimates are shown here.

## Uploading a return

Choose Upload return on the Returns screen, pick the copy and choose the workbook file. Only copies that are issued or returned and have a generated workbook can be chosen. If the file is refused, the reason is shown on the form and nothing is saved. A copy can have only one return waiting for review at a time: approve or reject the staged return before uploading another for the same copy. Uploading stages the return and opens its page.

## Checks on upload

SARA refuses a file that is not a SARA round workbook, a workbook of another format, a workbook of another copy or round, an old version of the copy, a workbook whose Meta sheet or hidden columns were altered, and a copy that is void or already imported. After these checks every row is read. A row with no changes and no result is ignored. A row whose values changed from the issued workbook, or that has a result, is evaluated, and anything wrong with it becomes an exception. Values you changed in SARA after the workbook was generated are never reverted by a cell the technician did not edit.

## Exceptions

Each exception names the sheet and row and says what is wrong. Every exception must be resolved before approval. Skip row means nothing from that row is written, and an existing asset on it counts as not reported. Accept keeps the row and records the decision. Use choice (pick) lets you choose the correct value from a list.

Unknown asset: the asset is not on this copy; skip the row. Duplicate row: the asset appears twice; the second row is ignored unless you accept it instead. Read-only changed: the technician changed a read-only value; accepting confirms it is not applied. Bad value: a value is not valid for its field, such as a result not in the list, an unreadable date, a severity not on the scale, or a barcode used by another asset; skip the row. New location: the location named is not in the register; accept creates it, pick uses an existing location, skip row drops the row. Unknown class: the class text is not a class of the sheet's subsystem; pick the right class or skip the row. Class changed: accept moves the asset to the new class. Unknown manufacturer: pick the right manufacturer; the written text is kept as an alias. Missing required: a required value is blank; skip the row. Unknown initials: the initials are not all technicians; accept keeps the text as written and links only the known technicians. Defect on pass: a defect is described but the result is not a fail; accept raises the defect anyway. Parent unresolved: the parent barcode is not a container on the site; accept leaves the asset with no parent. Child elsewhere: the asset is not at its parent's location; accept. Container has children: a removed container still has active assets inside; accept clears their parent link. Duplicate value: the same unique value is on two rows; skip the second. No result: values were changed but no result was given; accept applies the changes and the asset stays not reported. No work order: no single work order rule covers a frequency; accept records the result without a work order for it. Not billable: the matching rule is not billable; accept.

## Approving

Approve is refused while any exception is unresolved and shows how many are left. Approval is one all-or-nothing step: accepted new locations are created, new assets are added with their asset refs, changes are applied, results are recorded, work orders are created for the highest matching frequency of each result, defects are raised, removed assets are marked removed, and the copy becomes imported. When every copy of the round is imported, the round is approved. Everything is recorded in the audit log under your name.

## Rejecting and re-uploading

Reject asks for confirmation, then discards the staged return and writes nothing. The copy goes back to issued at the same version, so the technician can fix the same file and you can upload it again. If no other copy of the round is waiting, the round returns to issued.

## Not reported assets

The Not reported panel lists every asset on the copy that has no result in this return: rows the technician left alone, rows you skipped, and rows with changes but no result. They keep their last recorded state and stay due until a later return reports them.
