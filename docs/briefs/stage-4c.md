# Stage 4c brief: Quote Builder and the rate card import

Agreed by Caleb 2027-01-01 ("continue working through to 4d"; rate card import moved here from
4a5-2, "yes i agree push rate card back to 4c"; PDF by a Python library: "Yes, add reportlab for
quote PDFs", which replaces the 2026-12-27 "browser print to PDF, no new package" for quotes only;
company details on quotes from the 4b-1 Company details screen). Stage page: `projects/sara/stage-4c`.
Base: branch `stage-4b-2-contract-screens` (not yet merged). Branch: `stage-4c-quotes`.
Spec: 8, 8b, 8c, 10.3, 11a rule 5, 11c, 13 stage 4c. Use the 4b components (managed list, side panel,
record screen) throughout.

Loop link: open defects -> quote -> approved quote -> defects approved; and a customer's rate card
sheet -> rate lines without typing. Scenario steps: 18 and 19 (new).

## 1. Rate card import (reference_import)

1. Same pattern as the 4a5-2 task list import (upload, sheet, heading row, map columns once per
   client and saved, preview, apply in one transaction). Target: a contract (picked). Columns:
   class (by class name or the client's class code), frequency (by code or name; blank = remedial),
   kind (service or remedial; blank = service when a frequency is given, else remedial),
   variant (optional), unit price, description (optional), SOR code (optional; SOR codes are not
   important to Caleb, never required).
2. Preview: new lines, changed prices (old -> new), unchanged, and rows that cannot be read
   (unknown class, unknown frequency, no price, a price that is not a number), each with its row
   number; unknown class and frequency names are resolved once per client in the preview
   (pick a class or frequency, or skip), and the choice is saved with the mapping.
3. Apply writes through `pricing.api` only (set_rate_line or a new bulk function); never deletes a
   rate line that is not in the file unless `Replace existing` is ticked (then shows the count that
   will be removed first). Audited.
4. Boundaries: reference_import gains `pricing.api` as an allowed import (it already has
   register_import.api and class_library.api); call this out in the commit message; nothing
   imports reference_import; no other contract changes.
5. A missing rate is never an import error; it stays billing's "unpriced" (Caleb 2027-01-01).

## 2. Quote Builder (quotes)

1. Quotes list (Quotes section of the menu; the Quotes home tile returns): number, contract,
   site, status badge, client ref, total ex GST, issued on, valid until; filters by contract,
   site and status; `New quote`.
2. New quote: choose contract and site, then pick open defects (status open) by site, round,
   subsystem, class group and severity, with the asset, location, description, severity,
   category and the technician's estimates (material, labour, plant as written) shown on each
   row. Defects flagged needs_inspection are listed apart as "To be quoted after inspection"
   and cannot be added (8c.2). A defect already on another draft or issued quote shows that
   quote's number and cannot be added twice.
3. Quote record screen (record pattern): header (number from the Company details prefix plus a
   sequence, never reused; contract; site; status; client ref; valid until = issue date +
   Company details validity days; notes), a Defects panel (each defect with its estimates beside
   it), a Lines panel grouped by defect plus a general group, and Totals.
4. Lines (8c.1), added beside the list with an add row:
   - Remedial: pick a remedial rate line of the contract (class filtered to the defect's class
     first), qty; price = unit price x qty.
   - Labour: role, work type, hours; hourly rate from the 8b lookup in `pricing.api` (first
     match wins: contract rate for role and work type, explicit; contract rate for role, all
     bands, x multiplier; role default x multiplier); price = rate x max(hours, role minimum).
     The looked-up rate and the rule that gave it are shown on the line.
   - Part: description, cost, qty; price = cost x (1 + contract parts markup %) x qty.
   - Prices are worked out when a line is saved and stored on the line (a later rate change
     never alters a saved quote); `Reprice` on a draft recalculates every line and shows the
     changes.
5. Totals: subtotal ex GST, GST per the contract setting (inclusive, exclusive, exempt as the
   Billing Report does), total. Decimal arithmetic, rounded to cents per line.
6. Status (8c.3, 8c.4): draft -> issued -> approved / rejected; issued -> expired when valid
   until has passed (checked on view and by a management command; no scheduler needed).
   Issue is refused with a message when the contract requires a client reference and none is
   set. Only a draft can be edited. Issue moves its defects to quoted; Approve moves them to
   approved; Reject or expiry puts them back to open (unless on another live quote). Every
   change is audited. Rectification stays manual (v1).
7. Outputs (8c.5, section 10 rules: no internal fields, no technician notes, estimates never
   shown to the customer):
   - PDF with reportlab (add to the pinned requirements; pure Python, no system packages):
     company details block and logo (4b-1), client and site, quote number, dates, client ref,
     lines grouped by defect (asset ref, location, defect description), totals with GST,
     validity. A4, fits page breaks, no internet fonts.
   - Excel (openpyxl): the same content, one row per line, totals formulas-free (values).
8. Defect Report (10.3): the quote status and quote number show beside each defect.
9. Boundaries: quotes -> pricing.api and core only (11a rule 5); defects change status through
   a core function (add one if missing); no other module imports quotes except reports (api).

## 3. Tests and scenario

1. Rate card import: mapping saved and reused, unknown class resolved once and remembered,
   changed prices previewed, Replace existing count, non-number price row, SOR optional,
   boundary (lint-imports).
2. Labour lookup: property tests (Hypothesis) over the three rules and the minimum charge.
3. Quotes: needs_inspection excluded and listed apart; a defect cannot be on two live quotes;
   client ref required to issue; statuses move defects as in 2.6; expiry; reprice; GST modes;
   part markup; PDF opens (parse the PDF bytes: page count, the quote number and total present);
   Excel matches the quote; golden JSON for the demo quote lines and totals (hand checked).
4. Scenario step 18 (`test_18_quote`): from the scenario's failed assets, a coordinator builds a
   quote with a remedial line, a labour line in an after-hours band and a part, one
   needs_inspection defect left off; issues it with a client ref; approves it; the defects are
   approved; totals match a hand calculation.
5. Scenario step 19 (`test_19_rate_card_import`): a fictional rate card sheet (service and
   remedial lines, one unknown class resolved in the preview) fills a contract's rate card and
   the round's billing prices the previously unpriced links with `Price again`.
6. `make check` green (`-n auto`), coverage floors held, `lint-imports`, `check_help` (guide pages:
   quotes, rate card import), `makemigrations --check` clean.
