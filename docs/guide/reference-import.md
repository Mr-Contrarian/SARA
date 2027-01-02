# Reference sheets

## Overview

Reference sheets are the client files SARA reads so you do not retype them: a classification sheet (which details each class code requires) now; task lists and more follow in later sections of this page.

## Import a classification sheet

A client's classification sheet lists its class codes and which details (barcode, make, model, serial) each code requires. Open Setup > Import a classification sheet (needs the right to change class codes). Choose the client and upload the .xlsx; choose the sheet and the heading row (the sheet may have a title above the headings), then say which file column is which: the code (required), subsystem, asset type, and the Y/N columns for barcode, group, make, model and serial. SARA picks columns by their heading text; change any it got wrong.

Matching is by code only (trimmed, not case-sensitive): the names in the file are shown for reading and never matched, so `Card Reader` in the file and `Reader` in SARA match when they share a code. The preview lists the codes in both with the flags that change (for example `barcode N -> Y`), the codes in SARA that are not in the file, and the codes in the file that no class uses yet (no class is created). Apply writes only the codes in both, in one go, with one audit entry per changed code. `Y`, `Yes` and `True` read as yes; `N`, `No` and a blank read as no.

Customer report fills (handover and asset register) then report `Missing required details`: the assets whose class code, or its subsystem's code when the class has none, requires a barcode, make, model or serial the asset lacks. The list downloads from the fill report; the filled rows are not changed and the fill is never blocked.

## Import task lists

Setup > Import task lists reads a client's job plan sheet and writes site task lists. Choose the client, one or more of its sites and the file. Map the columns (Subsystem, Asset type, Frequency, Task number, Task text, Active), then Resolve.

Resolve shows each distinct frequency text with a SARA frequency (guessed from text such as `6 Monthly` or `Annual`, or remembered from last time) and each distinct asset type with the classes it applies to. Tick every class that should get the tasks: one job plan line can feed several classes, and each gets the same ordered tasks. Classes are pre-ticked when their name matches the type (ignoring capitals, spacing and a trailing s). Nothing ticked, or no frequency, leaves those rows out; the preview lists them.

Tasks are ordered by task number (numbers first, then text, then blank), with file order breaking ties. Rows marked inactive are skipped. A repeated task number for the same type and frequency keeps the first. The preview shows each site, class and frequency as new, unchanged or replaces N tasks. An existing list is only replaced when you tick Replace existing lists. Your class and frequency choices are saved per client for the next import. Nothing is written until Apply.

## Import a rate card

Setup > Import a rate card reads a customer's rate card sheet and fills one contract's rate lines, so prices are not typed. Choose the contract and the file (needs the right to add rate lines). Map the columns: Class and Unit price are required; Frequency, Kind, Variant, Description and SOR code are optional. SOR codes are never required. Your column choices are saved for the client and used next time where the headings are still in the file.

Class is matched by the class name or by the client's class code (ignoring capitals, spacing and a trailing s). Frequency is matched by code (`6M`) or text such as `6 Monthly` or `Annual`. Where a text is not recognised, Resolve lists it so you can pick the SARA class or frequency, or leave it out; the pick is remembered for the client. Kind is `service` or `remedial`; left blank it is service when the row has a frequency, else remedial. A service line needs a frequency and a remedial line must not have one. Prices may carry `$` and thousands commas and are rounded to cents; a blank or non-number price, or a negative one, cannot be read.

The preview counts new lines, changed lines (the price shows as old -> new), unchanged lines, and lists every row that cannot be read with its row number and the reason. A line that repeats an earlier row keeps the first. A blank Description or SOR code in the file leaves the stored one alone. Lines of the contract that are not in the file are kept unless you tick Replace existing; the preview then shows how many will be removed. Apply writes everything in one go and every change is audited. A rate that is not in the file is never an error: the asset stays unpriced in Billing until a rate is added, then Price again.

## Import client asset IDs

Setup > Import client asset IDs reads the sheet a customer's FM company sends back and stores their asset ID on our assets, so quotes and customer templates carry it (needs the right to change assets). Choose the client and the file. Map the columns: Client asset ID is required, plus Barcode and/or Site asset ref. Site is optional; without a Site column, choose the site on the screen when matching by site asset ref. Your column choices are saved for the client.

Each row is matched to an active asset of the client by barcode first, then by site asset ref within the site. The preview sorts every row: Will set (the asset has no ID yet), Same (already that ID), Will change (the asset has a different ID), Not found, Conflict (barcode and site asset ref point at different assets, or one value is on several assets), Duplicate (the same ID is on two rows for different assets, or already belongs to another asset, which the note names) and Refused (the value cannot be stored). A differing ID is overwritten only when you tick its row. A client asset ID can never be on two assets of one client. Rows with a blank ID are skipped. Apply writes all ready rows in one go and every change is audited; nothing is written before that.
