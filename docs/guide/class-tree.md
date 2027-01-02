# Class Tree

## Overview

The class tree organises asset classes into groups. A top-level group is called a subsystem: Intruder Detection, Access Control, CCTV, Intercom and Fire come ready-made. Under a subsystem you may add as many levels of sub-groups as the contract needs, and every asset class belongs to exactly one group. Open Setup, Class tree. Groups and classes show together as one tree, indented under their parent.

## Groups

Give a group a name and, for a sub-group, choose its parent. A name must be unique among the groups under the same parent, so two different subsystems may each have a group called Panels. A group may not be moved under itself or under one of its own sub-groups: the save is refused with a message saying it would make a loop. The order number only decides how groups are listed.

## Classes in the tree

Open Asset classes and choose the group each class belongs to. Tick "container" when assets of the class hold other assets, such as a cabinet or a rack; see the containers page. A subsystem sheet in a round workbook lists every class found anywhere under that top-level group, however deep.

## Rules follow the tree

A work order rule is set for a group. It applies to every class in that group and in the groups below it. Two rules for the same site and frequency clash when one rule's group is the other's group or sits above it, and their dates and scope overlap.

Worked example: CCTV has a sub-group Cameras, and Cameras has a sub-group Domes. A rule for CCTV, 6M, from 1 January 2027 open-ended covers dome cameras. Adding a second rule for Domes, 6M, from 1 July 2027 is refused with "Overlaps rule #12", because the CCTV rule already covers them. Ending the CCTV rule on 30 June 2027 first makes the Domes rule acceptable. A rule for the sibling group Pan-tilt units does not clash with the Domes rule.

## Using the tree screen

Open Setup, Class tree. Each group row has Add child (a sub-group, or a class), Move to..., and Delete. Click a name to edit it in place; the change saves as you leave the box. Drag the handle, or use the up and down buttons, to reorder groups among their siblings; a group cannot be dragged to a different parent.

To change a group's or class's parent, choose Move to..., pick the new parent and read the impact: how many assets, sites, client class codes, task lists and work order rules are affected. Nothing moves until you press Confirm move. A move that would put a group inside itself is refused. Choose Edit on a class to open its side panel with every field, including its aliases. A group that still holds classes or sub-groups cannot be deleted; the message says what it holds.
