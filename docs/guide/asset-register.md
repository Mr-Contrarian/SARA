# Asset Register

## Overview

The asset register lists every asset on a site: class, location, parent container and the values of its fields, such as description, manufacturer, model, serial and barcode. Each asset has an asset reference issued by SARA. Which values an asset can hold is decided by the fields set up for its class; see the fields and value lists page.

## Assets

The asset reference is the letter A and six digits, for example A000001. It is issued when the asset is first saved and is never reused, even if the asset is deleted. It cannot be edited.

An asset's location must belong to the asset's site. Status is active, removed or replaced; a replaced asset points to its replacement. The asset form shows one entry per field that applies to the asset's class, once the class is chosen. A class that is a container needs a barcode. The form also shows the suggested parents for the asset's location; see the containers page.

Search the register by asset reference or by description. Typing a barcode exactly lists the asset with that barcode and, if it is a container, everything inside it.

## Filtering assets by location

In the Assets list, choose a site first. A filter then appears for each location level the site uses, titled with the site's own names (for example Building, Floor, Room). Each lists only the values found among the assets already narrowed by the site and the higher levels; choosing a level clears the lower ones. The Location column shows the full path (Block A / Ground / Main). Search matches the asset ref, the description, every location level and the barcode.
