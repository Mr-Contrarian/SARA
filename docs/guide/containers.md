# Containers

## Overview

A container is an asset that holds other assets: a cabinet, a rack, a chassis. Mark the asset class as a container in the class tree, and then give each asset inside it a parent. Containers can nest to any depth. A container must carry a barcode, so that scanning it finds everything in it.

## Parent rules

An asset's parent must be active, must be of a container class, and must be on the same site. An asset can never be placed under itself or under something it contains; the save is refused with a message saying it would make a loop. Deleting a parent leaves its children in the register with no parent.

## Suggested parents

SARA suggests a parent from the asset's location. It looks at the asset's full location path, from the first level down to the last filled level, and finds containers on the same site at exactly that place. If there are none, it drops the last level and tries again, down to the first level alone. The first place with any container gives the suggestions, listed by barcode.

Worked example, the perimeter cabinet: an energiser sits at Block A / Perimeter / Zone 3 / EC Cabinet 3. The cabinet EC-3 is an asset at Block A / Perimeter / Zone 3. There is no container at the full path, so the last level is dropped and EC-3 matches Block A / Perimeter / Zone 3. It is suggested; a cabinet at Zone 4 is not.

Worked example, the comms-room rack: a switch is at Block A / Level 1 / Comms / Rack Row. The racks RK-1 and RK-2 are both at that path, so both are suggested in barcode order and you choose. A single suggestion can be accepted in bulk: select assets in the register and run "Accept suggested parent". Assets with no suggestion, with two or more, or that already have a parent are left alone, and the count set is reported.

## Finding by barcode

Type a barcode exactly in the asset search box. If it belongs to a container, the container and everything inside it, at any depth, are listed. Any other search matches the asset reference and description.
