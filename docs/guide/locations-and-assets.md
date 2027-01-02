# Locations and assets

## Overview

A site's locations have up to four levels named on the site. Assets sit in a location and belong to a class; every active field of the class is recorded on the asset.

## Using the locations screen

Choose a site to list its locations. Change a level name in place: the new name applies to that level everywhere below it. Add a location in the add row (level 1 first; levels fill left to right). Use Move to... to move a location and everything below it under another location; the page shows how many locations, assets and work order rules are affected before you confirm. A move that would loop, exceed four levels or clash with an existing location is refused with the reason. A location used by assets or work order rules cannot be deleted.

## Using the assets screen

Filter the register by site, level 1, group, class, make, model, status and text. Choose a site and class and press Add asset to open the side panel; the fields of that class appear in it. The asset ref is given by the register and is never edited.

## Using the asset record

Open an asset from its ref. Details shows the class, location and every active field, editable by Coordinators. History lists its round results newest first (round, date, result, technician, notes), Defects its defects with severity, category and status, and Audit its changes. Move to... moves the asset and anything it contains to another location of the same site. Before you confirm it shows the impact: how many assets move, its open defects, and the work order rules with a location scope that stop or start covering the assets that move. The move is audited. Retire marks the asset removed; Replace opens a page to choose the replacing asset of the same site, then marks the old one replaced. Assets are never deleted.
