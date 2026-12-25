# Work Order Rules

## Overview

A work order rule says which client and contractor work order numbers apply to a site, subsystem and frequency, for which buildings, and between which dates. Rules replace a work order column on the sheet.

## Scope

Leave the buildings list empty to cover the whole site. List building names to limit the rule. A level may be set only when exactly one building is listed.

## Overlapping rules

Two rules for the same site, subsystem and frequency may not overlap in both dates and scope. A blank "valid to" means open-ended. Scopes overlap when either covers the whole site or they share a building. The exception: two rules for the same single building with different levels do not overlap. Saving an overlapping rule is refused and the message names the rule it clashes with.

## Billing mode

"Per asset" bills each asset at its rate. "Fixed amount per round" bills the one amount you enter for the round, and the amount is required in that mode.
