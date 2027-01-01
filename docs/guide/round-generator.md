# Round Generator

## Overview

A round is one visit cycle for one site under one contract (a site is shared by every contract of its client, so choose the contract; it must belong to the site's client): a period label such as 2027-H1, the frequencies being serviced, and planned start and end dates. The Round Generator splits the site's active assets into workbook copies, one Excel file per copy, which the technicians fill in offline on their laptops. Open Rounds from the Setup page to see every round with its site, period and status. Plan a round with the Plan a round button on the Rounds list. A round starts as planned and becomes issued the first time any of its workbooks is generated.

## Copies

A copy is one workbook handed to one or more technicians. The round page lists each copy with its number, technicians, asset count, version and status, and a Download link once the workbook exists. Every active asset of the site must be in exactly one copy, so no asset is missed and no asset is serviced twice. A copy that has been imported or voided can no longer be generated again.

## Allocating assets

Choose the number of copies, then for each copy enter the technicians' initials separated by commas and how the assets are chosen. "All assets" takes everything; "Subsystem" and "Level 1" take the names you list ("Building" is still accepted for "Level 1"); "Asset refs" takes the listed refs such as A000123. Saving replaces any earlier allocation for the round. The allocation is refused, and nothing is saved, when an asset would be in no copy, when it would be in more than one copy, when a technician, subsystem, level 1 name or asset ref is not known, or when the round has already been issued. The message names the assets or names at fault so you can correct the form and save again.

## Generating workbooks

The Generate button builds the workbook for every live copy. Each workbook has one sheet per subsystem, a Tasks sheet listing the checks for each asset class and applied frequency, and a Help sheet for the technician. The contract must have a severity scale first, because the defect severity list comes from it. If the contract has no sheet template, the default template with all fields is created and used. Workbooks have no macros. Download names look like DEMO-S1_2027-H1_copy1_v1.xlsx.

## Parent barcode and filters

Each subsystem sheet has a parent barcode column naming the cabinet, rack or panel an asset sits in. It is pre-filled from the register, and its dropdown lists the containers on the site. A barcode that is not listed is accepted with a warning, so a container missing from the register can still be recorded. Row 2 of every sheet has filter buttons over all columns and data rows, so a technician can show one location or look up a container's barcode. Sorting is allowed. Which columns appear is set in the sheet template, see the Sheet Designer guide.

## Regenerating

Generating a copy again produces version 2, 3 and so on. Only the latest version should be used. Older files stay on disk but the copy points to the newest. A returned workbook that was built from an older version is a matter for Return Review, not for this screen.

## A sheet for every subsystem the site covers

The workbook has one sheet per subsystem that the site's work order rules cover on the round's date, even when the site has no assets of that subsystem yet (the sheet then has no asset rows, so the technician can add them). A subsystem whose only rule ended before the round gets no sheet. A copy allocated by subsystem gets only its own subsystems.

## Typing a room that is not in SARA

The location cells (Building, Floor, Room and so on) warn instead of refusing. If the technician types a room SARA does not have, Excel asks whether to keep it; Yes keeps it, and the coordinator confirms it on import (see Return review, Locations found on site).

## Work order numbers

Each round has its own client and contractor work order numbers for every work order rule that applies to it. Planning a round copies them from the previous round of the same site and contract, or from the rule itself for the first round. The round screen shows them in the Work order numbers panel; Coordinators and Admins can change them with Edit numbers, and each change is recorded in the history. Billing, the review screen and the round handover use the round's numbers. Once a return of the round is approved the numbers are fixed: "Work order numbers are fixed once a return is approved." A round planned before this was added keeps using its rules' own numbers.

## Plan a round

Rounds, Plan a round (Coordinators and Admins). Site: any site, shown as client code, site code and name. Contract: an active contract; it must belong to the same client as the site. Period label: your own name for the round, for example 2027-H1 (required, up to 60 characters). Frequencies: tick every frequency due in this round (at least one). Planned start and end are optional dates; work order rules are matched on the days between them, or on today when both are blank. Saving opens the new round and says how many work order numbers were set. The numbers come from the previous round of the same site and contract; for the first round they come from the work order rules themselves. Change them on the round screen before the first return is approved. Rounds can no longer be added in the Django admin.
