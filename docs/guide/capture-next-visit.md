# Capture next visit

## Overview

Some asset details cannot be captured at the desk: a serial number, a barcode, a room name. SARA does not make anyone remember them. An asset needs capture when a field marked Capture on site when blank (Setup, Fields) is blank for its class, or when its location has a blank level and the site has Capture blank location levels switched on (Setup, Sites; off by default). The class code ticks (barcode, make, model, serial required) do not list an asset by themselves. What is missing is worked out each time it is asked for and is never stored, so an asset drops off the list by itself when a return brings the value in.

## Capture settings

On Setup, Fields, a field with Capture on site when blank ticked has a second choice: for every class it applies to, or only where the client class code requires it. The second uses the required ticks of the client class code (barcode, make, model or serial) for the field that has that role, so a barcode is asked for only on the classes whose code requires one. A field with no such role cannot use it; the screen says why. The ticks keep driving the missing-details text on the customer reports as before.

## The Capture next visit screen

Open Contracts, Capture next visit. Choose a site, then narrow by class group, class, a location level or one missing detail. Each row shows where the asset is, its class, description, barcode and what is missing, for example Serial, Barcode. The counts above the list show how many assets lack each detail. Export to Excel saves the current list.

The Home page shows how many assets need capture in Needs you.

## In the round workbook

There is no To capture column. Every cell of a flagged field that is blank on an asset that needs it is shaded and carries an Excel comment, Missing: capture on site. Blank location level cells are shaded the same way when the site setting is on. Change the comment text under Setup, Company details. Filling the cell and returning the workbook takes the asset off the list.

## Reviewing a return

The return review shows how many assets were captured this round (they needed capture before and do not now) and lists the ones still missing.
