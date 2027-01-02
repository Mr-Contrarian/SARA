# Labour Card

## Overview

The labour card holds hourly labour pricing: classes, roles, work types (time bands) and the contract's own rates. It is used wherever the work is charged by the hour instead of per asset, for example on a quote for remedial work. Classes and roles are company-wide, and each contract then says how far its own rates differ from the defaults.

## Labour roles

A role belongs to a class such as Service, Install or Project. Fields you fill in: the class, the role name (for example Senior Technician), the default hourly rate, the minimum charge in hours, and an optional cost rate which records what the role costs you, kept for margin reporting later. The minimum charge means a short job is billed as at least that many hours.

## Work types

A work type is a time band with a multiplier: Normal 1.0, After hours 1.5, Weekend/public holiday 2.0 ship with SARA. Work types apply to all contracts. Add one only when your business really has another band.

## Using the labour setup screens

Open Setup, then Labour classes, Labour roles or Work types. Each is a list with an add row at the foot: fill it in and press Add, and the row stays open for the next entry. Click a cell to change it in place; a refused value (a name already used, a missing rate) shows its reason on the cell and keeps the old value. A role belongs to one labour class and has a default rate, a minimum charge in hours and an optional cost rate. A work type is a name and a rate multiplier, for example 1.5 for after hours. Delete a row only when nothing refers to it; otherwise the message says what does. Rates per contract are still set under Contract labour rates.

## Contract labour rates

For a contract and role, set either an explicit hourly rate (used as is, for contracts that publish flat after-hours rates) or a rate override (multiplied by the work type's multiplier). Leave the work type blank to cover all bands. Setting both or neither is refused. If the contract has no entry, the role's default rate times the multiplier applies.

Worked example: the fictional role Service > Senior Technician has a default rate of 100.00 and a minimum charge of 2 hours. The Demo Contract has an override of 90.00 with the work type blank, so after hours costs 90.00 x 1.5 = 135.00 an hour. A 1-hour after-hours job is billed as 2 hours: 270.00.

## Using the contract labour rates screen

Open Contracts, then Contract labour rates. Filter by contract, then add a row: the contract, the labour role, the work type (blank means all time bands), and either an explicit rate or a rate override. Click a cell to change it in place; a refused value shows its reason on the cell and keeps the old value.
