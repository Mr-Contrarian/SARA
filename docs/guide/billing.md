# Billing

## Overview

Billing keeps one line for every service that can be billed. Lines are written when a return is approved, copied from the rule, the asset and the rate card at that moment, and never changed afterwards. Coordinators and Admins can see billing lines (read only, in the admin) and the Billing Report; nobody edits them.

## When lines are written

When you approve a return, every result that is Pass or Fail - defect raised gets one line for each work order it is linked to, if the work order rule is billable and billed per asset, and the contract has a rate line for the asset's class, the frequency and the asset's variant. Not tested, Removed and New asset results never bill (a new asset that was also serviced has a Pass or Fail result and does bill). Where several frequencies apply, each is billed on its own under bill-each, and only the higher one under supersede, because the return links only the frequencies that count.

## Frozen copies

A line keeps its own copy of the contract number, the client and contractor work orders, the asset reference, class, client codes, frequency, variant, quantity, unit price and total. Renaming a class, changing a work order or changing a rate afterwards changes no existing line, and the database refuses an update to any of them. A result, a rule or a round that has billing lines cannot be deleted.

## Lump sums

A rule that is billable and billed as a fixed amount per round writes one lump-sum line, with the fixed amount, when the last copy of the round is approved, not before. The results linked to it are listed under it at 0.00 and get no asset lines. A fixed rule with no linked result bills nothing and is listed under the Billing Report's exceptions as "lump sum not billed: no results".

## Results with no rate

A result that is Pass or Fail - defect raised and linked to a billable per-asset work order, but whose work order has no rate line for the asset's class, frequency and variant, is not a review exception: approval writes lines for the priced links only. The Billing Report's Exceptions section lists every such link with the asset reference, the frequency and the reason "No rate for {class} {frequency}", with the variant in brackets when the asset has one.

Add the missing rate line on the contract, then open the Billing Report for the round and press Price again (Coordinator and Admin). Each listed link that now has a rate gets its line, written exactly as approval writes it, and a message says how many lines were added and how many are still without a rate. Lines that already exist are never touched, exported or not, and a result is never billed twice for the same frequency: pressing Price again a second time adds nothing. The button only shows while something is listed.

## GST

Lines carry amounts as priced on the rate card and never a tax amount. The Billing Report works GST out once on its subtotal, from the contract's GST setting: exclusive adds 10% of the subtotal; inclusive treats prices as already including it, GST is the subtotal x 0.1 / 1.1 and the total equals the subtotal; none shows no GST. Amounts are rounded half up to the cent. The rate comes from the SARA_GST_RATE setting (0.10 by default).

## Billing CSV export

On the Billing Report, Export billing CSV (Coordinator and Admin) downloads one row per billing line, UTF-8 with a byte order mark, comma separated, with a header row. Columns: contract_number, client_wo, contractor_wo, asset_ref, client_asset_id, class, SOR code, client_group_code, client_class_code, frequency, variant, qty, unit_price, total, kind. Rows are ordered by client work order, asset reference and frequency. The first download stamps exported_at on lines that had none and the report then shows "Exported" with the date; a later download does not move it. No internal fields are in the file.
