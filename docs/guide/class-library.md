# Class Library

## Overview

The class library holds the class tree, fields and value lists, frequencies, asset classes and the task list for each class at each frequency. The library is shared by all contracts. Admins edit it. See the class tree, fields and value lists, and containers pages for the first three.

## Asset classes

An asset class belongs to one group of the class tree; its subsystem is the top-level group above it. Tick "requires barcode" when every asset of the class must carry one, "billable" when the class is charged, "rate variant required" when the price depends on a variant such as a size, and "container" when assets of the class hold other assets. Aliases list other names the class is known by.

## Task lists

A task list is the ordered work done for one class at one frequency, such as 6M or 12M. There is one list per class and frequency pair. Enter tasks as a JSON list of text, in the order they are performed. Empty tasks are refused.
