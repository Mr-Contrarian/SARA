# Getting around

## Overview

SARA opens in a shell: a dark bar across the top, a narrow rail of section icons down the left, and the page itself on the right. The top bar shows the product name, your company name when one has been set, a link to this user guide and your profile menu. The footer shows the SARA version, which is the first thing to quote when you report a problem. The same layout is used on every screen, so once you know where things are on one page you know where they are on all of them. The shell loads nothing from the internet, so it looks and behaves the same on a locked-down site laptop as it does in the office.

## Menu and Home

Home is the first page after you sign in. It shows one tile for each section you are allowed to use, and a list of items that need you. The rail on the left carries the same sections as icons: Setup, Contracts, Rounds, Returns, Quotes, Reports and Admin, always in that order. Selecting an icon opens a flyout listing the pages in that section; selecting a page opens it. Press Escape or select anywhere else to close the flyout. The section you are in is highlighted on the rail.

You only see what your role lets you use. A section with nothing in it for you is not shown at all, so a Viewer sees a shorter menu than a Coordinator, and the Reports and Admin sections may be missing entirely. Entries marked admin lead into the Django admin screens, which keep their own look until the setup screens move into the shell.

## Needs you

The Needs you list on Home gathers work waiting for someone, so you do not have to hunt through each section. Each line has a small coloured badge saying what kind of item it is, then a short sentence, and selecting it takes you straight to the page where you can act. For rounds, a line appears when a round is issued and some of its workbook copies have not come back, with the due date when there is one, and when a planned round has no copies allocated yet. The list is ordered by what is most urgent. If nothing is waiting, Home says so. A source of items that fails is skipped, so one broken module never hides the rest.

## Lists and columns

List screens, such as the list of rounds, show a table. The first column is a link to the record, and you can also select anywhere on a row. Above the table are the filters for that list. The Columns control lets you choose which columns to show and in what order: tick the columns you want, type a position number beside each, and save. Your choice is kept for your account and that list only. The first column of a list is always kept, so a row can always be opened. Reset to defaults returns the list to the columns it shipped with. Other people's column choices are not affected.

## Setup lists

The Setup screens (fields, frequencies, technicians and the others) are lists you change in place. To add a row, fill in the add row at the foot of the table and press Add; the row stays open for the next one, and a refused value shows its reason under the box it came from. To edit, click a cell in an editable column and type; the change saves when you leave the cell, Tab moves to the next cell and Enter to the same cell of the next row, and Esc puts the old value back. If the value is refused, the old value stays and the reason shows on the cell. Where a list has an order, drag the handle at the start of the row, or use the up and down arrows if scripts are off; the new order is saved at once as one change. Retire hides a row that is still used; Restore brings it back; Delete removes a row that nothing refers to, and if something does the message says what. A record too large for a row opens in a panel beside the list: Save closes it, Cancel leaves it unchanged. A tree, such as the class tree, has Add child on each group and a Move to... action that shows the assets and rules under the item before you confirm. Whether you can add, change or delete depends on your role; a Viewer sees the lists without the controls.

## Record screens

A record screen shows one item, such as a round, as a stack of panels under one heading. The heading carries a status badge, and the actions you may take sit at the top right. Under the heading is a jump list: select a panel name to scroll to it. Some panels are always present; others only show what exists so far. For a round the panels are Summary, Workbook copies, Allocation and History. Summary shows the lifecycle from planned to closed. Workbook copies lists each copy with its technicians, what it covers, its status and a download link once generated. Allocation shows how the copies split the assets and how many assets are in no copy yet. History lists the recent changes made to the round and its copies, newest first.

## Text size and density

Open your profile menu at the top right to change how SARA looks for you. Text size has three settings: small, medium and large. Density has two: comfortable, with generous spacing, and compact, which fits more rows on the screen. Save preferences applies both at once and returns you to the page you were on. The choice is stored with your account, so it follows you to any laptop you sign in on, and it does not change what other users see.

## Roles

Every account has one of three roles. A Viewer can read everything except the audit trail, and cannot change anything: the action buttons are not shown, and trying to reach an action directly gives a No access page. A Coordinator can also add, change and delete contracts, sites, assets, rules, rounds and rates, and can allocate and generate rounds. An Admin can do everything a Coordinator can, and also manages the class tree, field library, value lists and user accounts, and can read the audit trail. If you see No access on something you need, ask an Admin to check your role.
