# Capture next visit

## Overview

Some asset details cannot be captured at the desk: a serial number, a barcode, a room name. SARA does not make anyone remember them. An asset needs capture when a detail its class code requires is blank, when a field marked Capture on site when blank (Setup, Fields) is blank for its class, or when its location has a blank level that the site uses. What is missing is worked out each time it is asked for and is never stored, so an asset drops off the list by itself when a return brings the value in.

## The Capture next visit screen

Open Contracts, Capture next visit. Choose a site, then narrow by class group, class, a location level or one missing detail. Each row shows where the asset is, its class, description, barcode and what is missing, for example Serial, Barcode. The counts above the list show how many assets lack each detail. Export to Excel saves the current list.

The Home page shows how many assets need capture in Needs you.

## In the round workbook

Add the To capture column to a sheet layout (Sheet designer). It shows what is missing for that row, and the cells of the missing fields get a light fill. The column is read-only: a return ignores it. The Information columns are never part of the workbook check.

## Reviewing a return

The return review shows how many assets were captured this round (they needed capture before and do not now) and lists the ones still missing.
