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
