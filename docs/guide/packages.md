# Setup packages

## Overview

A setup package is one `.sarapack` file that carries setup from one SARA install to another: the definitions (class tree, fields, value lists, frequencies, severity presets, task list presets, labour classes, roles and work types) or one client's setup (its sites, contracts, rules, rates and templates). A package never holds assets, rounds, returns, results, defects, quotes, billing, audit, users or passwords.

Importing never overwrites on its own. New rows are added, rows that match are left, and where the file and your install differ you choose per row: Keep mine (the default) or Use the file's. Nothing is ever deleted. The whole import is one go: if one row cannot be applied, nothing changes and the message names the row.

## The file

A `.sarapack` file is a zip with a manifest, one JSON file per section and, where a section needs it, binary files (customer template workbooks). Records are written by name, code and path, never by database id. SARA refuses a file from a newer format version, a file whose zip holds names the manifest does not list, and a file over 50 MB (20 MB per part).
