# Work Order Rules

## Overview

A work order rule says which client and contractor work order numbers apply to a site, class group (a subsystem or a group below one) and frequency, for which level 1 locations, and between which dates. Rules replace a work order column on the sheet. A site belongs to the client, so every contract of that client may have rules at the same site; a rule's site must belong to the contract's client. Overlap is checked across all contracts at the site, and the message names the other contract.

## Scope

Leave the level 1 list empty to cover the whole site. List level 1 values (on most sites, building names) to limit the rule. A level 2 value may be set only when exactly one level 1 value is listed.

## Overlapping rules

Two rules for the same site and frequency, whose class groups are the same or one sits inside the other, may not overlap in both dates and scope. A blank "valid to" means open-ended. Scopes overlap when either covers the whole site or they share a building. The exception: two rules for the same single building with different levels do not overlap. Saving an overlapping rule is refused and the message names the rule it clashes with.

## Billing mode

"Per asset" bills each asset at its rate. "Fixed amount per round" bills the one amount you enter for the round, and the amount is required in that mode.

## Using the rules screen

Open Contracts, then Work order rules. Filter by client, contract and site. The add row takes every rule field: contract, site, class group, frequency, scope locations, the client and contractor work order numbers, the valid dates, and the billing settings. Click a cell to change it in place. A rule that overlaps another for the same contract, site, class group and frequency, or with dates that do not fit, is refused and the reason shows on the cell. An empty scope reads Whole site.
