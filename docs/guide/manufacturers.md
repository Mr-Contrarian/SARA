# Manufacturers

## Overview

The manufacturer register is the list of makes offered in the Manufacturer column of a round workbook. It is lenient: a technician can type any make, and the workbook only warns. When an import brings in a make the register does not know, SARA adds it and marks it Needs review so that someone can check the spelling.

## Using the manufacturers screen

Open Setup, Manufacturers. Each row shows the make, its aliases, how many assets carry it and a Needs review badge. Filter by Needs review or search by make or alias. Add a make in the add row at the foot.

Mark reviewed clears the flag: press the button on a row, or tick several rows and press Mark ticked as reviewed. Click a make to rename it. Renaming fixes the spelling on every asset that carries it and keeps the old spelling as an alias. Merge into... moves the assets of one make to another and deletes the merged make. The page shows how many assets move first. Remember this spelling is ticked by default, so the merged name becomes an alias of the target; untick it to move the assets only. Every merge and rename is one entry in the audit log.

### Adding an alias

Add alias on a make records another spelling that means it. An alias cannot be the name or alias of another make, and cannot be blank; spaces at the ends and repeated spaces are trimmed. Merge stays as it is.

In an import, the manufacturer table reads Is alias of. Pick an existing make, or another new name found in the same file (for example Senstrar as an alias of Senstar when both are new): the chosen name is created once and the misspelling is saved as its alias. An alias of a name that is itself an alias is refused. Spaces at the ends and repeated spaces in makes and classes are trimmed before matching.
