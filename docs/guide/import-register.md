# Import a register

## Overview

When you win a site that already has its asset register in a spreadsheet, you do not retype it. Upload the spreadsheet once, say which column is which, fix what does not match, and import. The site then has a register, and SARA generates its round workbooks from it. Import only adds assets: it does not update a site's existing register, and it does not bring in service history, defects or results.

Open Setup > Import register (Coordinator and Admin). The steps are Upload, Map, Resolve, Preview, Import and Result. Each step can go back.

## Prepare the file

The file is an .xlsx or .xlsm workbook. Macros never run. Formula cells give the value Excel last saved: if SARA warns that some formula cells have no saved value, open the file in Excel, save it, and upload it again. The sheet may have a title above the headings; you say which row holds the headings. A sheet may have up to 5000 data rows: split a bigger one. The client, the site, the subsystems, the classes' groups and the fields the file needs must already exist in SARA; import never creates them (it can add a class, a list item or a manufacturer you approve).

## Map the columns

Every heading in the file is listed with three sample values. Choose what each one is: Level 1 to Level 4, Subsystem, Class, the client's group or class code, Rate variant, one of SARA's fields, or Ignore. Level 1 and Class are required. Save the mapping under a name; SARA reuses it for the client's next site when the new file has the same headings. Mapping is by heading text, never by column letter. On a new mapping, a heading that is the same as a target's name (ignoring capitals and spacing) is picked for you, once per target. Ignored columns are folded away under Show ignored columns; they are still saved as Ignore. Untick Hide ignored columns and press Read to list them all.

## Resolve what does not match

SARA reads every row and lists what it could not match. A class it does not know is answered with Use class (the spelling becomes a class alias) or Create class. A list value it does not know is answered with Use item or Add to the list; the answer is remembered on the mapping. An unknown manufacturer is added on import, or you can pick an existing one (it becomes a manufacturer alias). Create class and Add to the list need the right to change the class tree and the value lists; a Coordinator uses the existing ones.

A subsystem the file names that SARA does not know is listed first, and answered with Use subsystem (pick an existing one) or Create subsystem (an Admin right; it makes a top-level group with that name, compared ignoring capitals and spacing, and never a second one). Once it is created in the answers, the classes under it can be created in the same pass; nothing is written until the import.

Each section (classes, list values, manufacturers) has an Apply to all control above its table: pick an action and press the button, and every row that offers that action is set to it. It runs in the page, with no request, and each row keeps its own list for changes. With scripts off it does nothing and the row lists still work.

## Resolve screens

Each row on Resolve and on Outstanding from import shows only what its chosen action needs. Decide later shows nothing more. Use class shows the subsystem list, then the classes of that subsystem. Create class shows the name (filled in) and the groups of the chosen subsystem. Without JavaScript every input shows and the Show classes button fills the class list; with it the button is hidden. For manufacturers, tick Is alias on a row to pick what it is an alias of: the closest spelling comes first, then the other new names, then the existing makes. Unticked, the make is created as a new manufacturer.

## Outstanding from import

A row with an unknown subsystem, class or list value no longer blocks the import. It is held back: the other rows import, and the held rows are stored with the run. They are not assets, so no register, report, round, count or billing shows them. The preview says how many rows will be held and why, and the result links to Outstanding from import (Setup menu; the Home page also shows a tile with the count per site).

Outstanding from import lists the held rows of a site across runs. Filter by run, by what is open, by the subsystem or class text as typed, or search. Tick rows, pick the subsystem and then the class (the class list shows only that subsystem's classes), or create a class (an Admin right), or pick a list value, and press Assign and import. Rows that still have something open stay in the list. Remember this answer saves the typed text as an alias of the chosen class for that subsystem text only, so 'Other' under one subsystem never remaps 'Other' under another. Discard needs a reason and keeps the row as discarded.

Uploading the same file again does not duplicate held rows: a row whose barcode or site asset ref matches a held row of an earlier run is a row error naming that run. Undo import removes the run's held rows, and is refused once one of them has been assigned.

## Barcodes

A barcode already used by an active asset of the client, or repeated in the file, is a row error. Some files repeat one barcode on many assets. The mapping's Repeated barcodes choice has three options, each with a line of help on the Map screen: Leave blank (the default for new mappings: a missing barcode stays blank, and in a group sharing one barcode the first row keeps it and the others are left blank, with no error), Substitute, and Refuse. Choose Repeated barcodes: substitute on the mapping and name the column whose value replaces a repeated or missing barcode (for example the client's own asset ID); the result lists each barcode that was changed. A class set to require a barcode refuses a row with none. Condition is a number from 1 to 5, 1 the best; any other value is a row error.

## Gap text

A blank location level followed by a filled one is filled with the mapping's gap text, `-` by default, so every location has no gaps. Trailing blank levels stay blank. Customer templates leave the gap text out of the location path.

## Skipped rows

The preview lists every row error with its row number, heading and message. Tick Skip rows with errors to import the rest; Import uses the box as it is when you press it, without pressing Update preview first. With row errors and the box unticked, Import still works and tells you which rows block it. Download skipped rows gives the skipped rows as they were in the file, with a last column Why skipped.

## Undo an import

Undo import removes the assets and the locations the import created, as long as none of those assets is in a round, has a result or has a defect. Classes, list items, manufacturers, codes and aliases stay. Once a round is planned from the assets, the import cannot be undone.

## Reuse a mapping

A saved mapping belongs to the client. When you upload a file for another site of that client and every heading the mapping uses is in the heading row, the mapping is picked for you and the remembered list answers apply, so there is little left to resolve.
