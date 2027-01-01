# Setup packages

## Overview

A setup package is one `.sarapack` file that carries setup from one SARA install to another: the definitions (class tree, fields, value lists, frequencies, severity presets, task list presets, labour classes, roles and work types) or one client's setup (its sites, contracts, rules, rates and templates). A package never holds assets, rounds, returns, results, defects, quotes, billing, audit, users or passwords.

Importing never overwrites on its own. New rows are added, rows that match are left, and where the file and your install differ you choose per row: Keep mine (the default) or Use the file's. Nothing is ever deleted. The whole import is one go: if one row cannot be applied, nothing changes and the message names the row.

## The file

A `.sarapack` file is a zip with a manifest, one JSON file per section and, where a section needs it, binary files (customer template workbooks). Records are written by name, code and path, never by database id. SARA refuses a file from a newer format version, a file whose zip holds names the manifest does not list, and a file over 50 MB (20 MB per part).

## Exporting and importing definitions

Setup > Export package lists every definitions section, all ticked. Untick what you do not want, name the package and press Download. A section other sections need is added for you (task list presets bring their classes and frequencies) and a note says so.

Setup > Import package takes a `.sarapack` file and shows it before anything changes: per section how many rows are new, the same as yours, or in clash, and for each clash the differing values side by side. Choose Keep mine (the default) or Use the file's per row, or tick Use the file's for every clash in a section. Press Import to apply. If one row fails, nothing is imported and the message names the row. Only an Admin can use these screens.

## Exporting a client's setup

Contracts > Export client setup, or Contracts > Clients > a client > Export setup (which chooses that client for you), packs one client's setup: the client, class codes, sites, locations, technicians, contracts (with defect category list and severity scale), rate lines, labour rates, sheet templates, work order rules, the sites' task lists (from the task list import, with the classes that share a list), customer templates (with their Excel files) and the saved import mappings. It never carries assets, rounds, returns, results, defects, quotes, billing or users, or a site's next asset number. The definitions those sections refer to (classes, frequencies, value lists) travel in the same file, so the file imports into an install that lacks them. Import works as for definitions: new rows are added, a clash keeps yours unless you choose the file's, nothing is deleted. Import the same file again and every row previews as same.
