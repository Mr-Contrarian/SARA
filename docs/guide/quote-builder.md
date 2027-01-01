# Quote Builder

## Overview

Quote Builder prices the defects found on a site. A quote belongs to one contract and one site, holds open defects and priced lines, and goes draft, issued, then approved or rejected. Nothing here touches billing.

## The quotes list

Quotes in the menu lists every quote with its number, contract, site, status, client reference, total before GST, issued date and valid-until date. Filter by contract, site or status, or search the number or client reference. New quote starts a quote.

## New quote

Choose the contract, then one of its client's sites, then tick the open defects to quote. Narrow the defects by round, subsystem, class group and severity. Each row shows the asset, location, description, severity, category and the technician's estimates of material, labour and plant, as written. Defects that need inspection are listed apart as "To be quoted after inspection" and cannot be added. A defect already on another draft or issued quote shows that quote's number and cannot be added twice.

## The quote record

The number is the Company details prefix plus a sequence. Numbers are never reused, even when a draft is deleted. Only a draft can be edited. Valid until is the issue date plus the validity days in Company details.

## Defects on a quote

The Defects panel lists each defect with the technician's estimates beside it, so the estimate can be priced. Remove takes a defect and its lines off a draft.

## Quote lines

Add a line beside the list. Remedial: pick a remedial rate line of the contract and a quantity; price is unit price times quantity. Labour: pick the role, work type and hours; the hourly rate is the contract's rate for that role and work type as it stands; else the contract's all-time-bands rate for the role times the work type multiplier; else the role's default rate times the multiplier. The price is the rate times the greater of the hours and the role's minimum charge hours, and the line shows the rule that gave the rate. Part: description, cost and quantity; price is cost plus the contract's parts markup, times the quantity.

Prices are worked out when the line is saved and stored on it. A later rate change never alters a saved quote. Reprice on a draft recalculates every line from today's rates and lists what changed.

## Totals and GST

Each line is rounded to the cent. The subtotal is the sum of the lines. GST follows the contract setting: added, included in the prices, or none. The Totals panel and the outputs show the amount before GST, the GST and the total.

## Issuing, approving and rejecting

Issue is refused when the contract needs the client's reference and none is entered, or when the quote has no lines. Issue moves its defects to quoted. Approve moves them to approved. Reject puts them back to open, as does expiry: an issued quote whose valid-until date has passed becomes expired when it is opened or listed, and `manage.py expire_quotes` expires them all. Rectifying a defect stays manual. Every change is audited.

## PDF and Excel

PDF and Excel give the customer copy: company details and logo, client and site, number, dates, client reference, lines grouped by defect with asset ref, location and description, totals with GST and validity. The technician's estimates, notes, costs and markup are never in them.
