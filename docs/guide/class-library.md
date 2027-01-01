# Class Library

## Overview

The class library holds the class tree, fields and value lists, frequencies, asset classes and the task list for each class at each frequency. The library is shared by all contracts. Admins edit it. See the class tree, fields and value lists, and containers pages for the first three.

## Asset classes

An asset class belongs to one group of the class tree; its subsystem is the top-level group above it. Tick "requires barcode" when every asset of the class must carry one, "billable" when the class is charged, "rate variant required" when the price depends on a variant such as a size, and "container" when assets of the class hold other assets. Aliases list other names the class is known by.

## Using the frequencies screen

Open Setup, Frequencies. A frequency is a code such as 6M and the number of months between visits. Click a code or months cell to change it in place; add a frequency at the foot; delete one only when no rule, task list or round uses it, otherwise the message says what does. Frequencies list by months, so there is no drag order.

## Task lists

A task list is the ordered work done for one class at one frequency, such as 6M or 12M. There is one list per class and frequency pair. Enter tasks as a JSON list of text, in the order they are performed. Empty tasks are refused.

## Using the task lists screens

Open Setup, Task lists. Choose a site (or Preset for the lists with no site), a class and a frequency to narrow the list, then click a class name to open its tasks. Each task is one line: click it to change it in place, drag the handle or use the arrows to reorder, delete one with Delete, and add a new one in the row at the foot. Every change saves at once and is recorded in the audit trail. A blank task is refused. The preset lists are the starting point for new sites; changing a site's list does not change the preset.

## Task lists per site

A task list can be kept at two levels: the preset in the library, which is the standard work for a class and frequency, and a site's own list, which overrides the preset at that site only. When a workbook is built, SARA looks for the site's list first, then the preset, and shows a plain message on the Tasks sheet if neither exists. The list is looked up per site, so the same class can carry different steps at different sites of one contract without a second class.

Copying the presets to a site gives it its own lists. There is no button for it yet: it is done by the demo and by later stages through the library's copy function. It copies every preset the site does not have yet and never overwrites a list the site already has, so running it again after the library grows only adds the new ones. Edit a site's list afterwards to add a step, such as checking the camera view against the site record, without touching the preset or other sites. Editing a preset does not change lists that were already copied, which is intended: a site's list is its own once it exists. A site with no list of its own for a class and frequency uses the preset.

The Tasks sheet in the round workbook lists only the work the site's work order rules cover. A class and frequency the rules do not cover is not shown, so the technician sees the work that will be billed and no other. If the contract's rule for several frequencies is "supersede", only the highest covered frequency of each class is listed; under "each", every covered frequency is. The sheet has filter buttons to show one subsystem or class.
