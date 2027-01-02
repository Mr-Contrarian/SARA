# Fields And Value Lists

## Overview

Fields decide what is recorded about an asset. Description, manufacturer, model, serial, barcode, condition and notes come ready-made; you add others, such as a lens size or a battery date, under Fields in the admin. Value lists hold the choices offered by list fields. Both are set up once and used by every asset form.

## Value lists

A value list has a key, a name and ordered items. Lists are kept in groups so a long set stays tidy. The ready-made list Condition holds the 1 to 5 condition scale, 1 the best. Items are never deleted: set "retired at" on an item instead. A retired item is no longer offered or accepted on new entries, but assets that already hold it, and any date before it was retired, still accept it.

## Fields

A field has a key (lower case, digits and dashes), a label, a type, an order and help text. The types are text, number, date, yes or no, and list. A list field needs a value list; the exception is the manufacturer role, whose choices are the Manufacturer register. A role links a field to a built-in meaning, such as barcode, and only one active field may hold each role. Tick "unique" to refuse a value already used by another active asset of the same client; other clients may repeat it.

Choose "applies to groups" and "applies to classes" to limit a field. Leave both empty and it applies to every class. A field set on a group also applies to every class in the groups below it. Untick "active" to retire a field: the stored values are kept but no longer shown or checked.

## Using the fields screen

Open Setup, Fields. Each field is a row: label, key, type, value list, the subsystem or group it is limited to, who sees it and whether it is active. Click a label, type, value list, group, audience or active cell to change it; the change saves as you leave the cell and a refused value shows its reason on the cell and keeps the old one (for example a list field with no value list). The key is fixed once the field exists. To add a field, fill the add row at the foot and press Add; the row stays open for the next one. Drag the handle, or use the up and down buttons, to reorder. Leave "only on subsystem or group" empty for a field that applies to every class.

Field order is one distinct sequence. Move a field up or down (or drag it) to change where it shows: in a new report layout, on an asset's record and in the round workbooks' field columns. A new field goes last. Changing the order does not change a layout a client already has; use Reset to default on the report to pick up the new order.

## Using the value lists screen

Open Setup, Value lists. Each list shows its group, its key (read-only after it is created), how many items it has and whether it is active. Click a name or group to edit it in place; add a list at the foot. Retire takes a list out of use without losing its items; a list nothing refers to can also be deleted. Choose a list's item count to open its items: a flat ordered list with an add row, edit in place, drag to reorder and Retire or Restore. Items are never deleted, only retired. The Groups button opens the value list groups, which are only folders: add, rename, reorder or delete an empty one.

## Worked example

Add a number field with key lens-mm, label Lens (mm), applying to the group Cameras. On a camera, entering 2.80 is stored as 2.8, and entering abc is refused with "Lens (mm): not a number". On an access reader the field is not shown at all. Typing a lens size on a reader through any other route is refused with "lens-mm does not apply to" the class name.

Values are checked the same way whether they are typed in the asset form or arrive from a returned workbook.

## Field audience

Every field has an audience, either Customer or Internal. Customer fields appear on customer reports, such as the service report that goes to the client. Internal fields stay inside the company and are left off anything the client receives, though they still appear on the technician's workbook and in the register. The choice is required: the admin form refuses to save a field until you pick one, so nobody publishes a field by leaving a box empty. Fields that existed before this setting was added were set to Customer, which is what they did before, so existing reports do not change.

Two ready-made fields arrive with the audience already chosen: Client asset ID, the client's own identifier for the asset, and Date installed. Both are customer fields. The Client asset ID has a role, so it can be recognised wherever it is used, and the usual rule applies that only one active field may hold a role. To keep a field private, for example a note about a difficult landlord, create it as Internal. Changing the audience later changes which reports show it from the next report onward; stored values are not touched. Internal columns on the round workbook, such as Tech notes, are covered on the sheet designer page.

## Site asset ref

One text field can have the role Site asset ref: the number the site itself uses for an asset, such as DS12. It applies to every class (a number, list or restricted field cannot take the role) and only one active field may have it. The ref is unique among a site's active assets, ignoring capitals; saving a clash is refused with "Site asset ref DS12 is already on A-000123." Removed assets do not count, and a different site may reuse the same ref.

Set a Site asset ref prefix on the site (for example DS) and a next number. A new asset with a blank site ref takes the prefix and the next number (DS1, DS2, ...). A ref typed by hand is kept and its number is skipped, never issued twice. After a register import the next number moves past the highest prefix-and-digits ref on the site, and never goes down, including after an undo. A site with no prefix leaves new refs blank.
