# User Accounts

## Overview

Every person who uses SARA has an account in one of three roles. Technicians have no account.

## Roles

Admin manages users, the class library, field library, value lists and settings, and can read the audit trail. Coordinator manages contracts, sites, assets, rules, rounds and rates, and can allocate and generate rounds. Viewer can read everything except the audit trail and cannot change anything. Role permissions are assigned to the groups Admin, Coordinator and Viewer when the database is migrated, and again whenever it is migrated later, so a permission added by hand to a role group is removed. See Getting around for what each role sees in the menu.

## Using the users screen

Open Admin, Users (Admin only). The list shows username, name, email, role, whether the account is active and the last login. Add a user with Add, or click a username to edit it in the side panel: username, name, email, role group (Admin, Coordinator or Viewer) and active. A new account cannot sign in until you use Set password, which asks for the new password twice and applies the password rules; the password is never shown or recorded. Accounts are never deleted: Retire makes an account inactive so it cannot sign in, and Restore turns it back on.

## Using the audit log

Open Admin, Audit log (Admin only). It is read only and shows the newest entries first, up to 500 at a time. Filter by user, record type, a date range or text in the record id. Click a row to see what changed: each field with its value before and after.
