# Severity Scales

## Overview

A severity scale is the list of levels a defect can be given when a technician finds a fault during a round. Each contract uses exactly one scale. The scale feeds the Severity dropdown in the round workbook and the severity columns in the reports, so the wording you set here is the wording technicians and clients see. SARA ships three read-only presets: "Critical / Non-critical / Recommendation", "Priority 1-4 with response times" and "Critical defect / Non-critical defect / Non-conformance". You never edit a preset. You copy one into the contract, then change the copy.

## Scales and levels

Start from the preset closest to what the contract says, copy it, and give the copy a name. SARA records which preset it came from, which only helps you trace its origin. A preset can never belong to a contract. For each level you fill in:

1. Priority rank: a number from 1 (most urgent) to 5. Ranks are unique within a scale, may skip numbers, and a scale holds at most 5 levels. The rank orders the dropdown and lets the Defect Report sort defects from contracts with different scales together.
2. Name: the short label shown in the workbook, up to 100 characters.
3. Description: a sentence telling a technician when to choose this level. Take it from the contract's definitions where it has them.
4. Target response in hours: optional. Leave it blank when the contract sets no response time.
5. Colour: an optional hex code, such as #c0392b, used to colour the level in reports.

Worked example: the fictional Demo Contract copies "Priority 1-4 with response times" and names the copy "Demo Contract priorities". The coordinator keeps Priority 1 at 4 hours and Priority 2 at 24 hours, and changes Priority 3 from 72 to 48 hours because the contract says so. Priority 4 stays at 168 hours with a green colour. The workbook dropdown now offers those four names in that order.

## Using the scales screen

Open Setup, Severity scales. The list shows each scale's kind (preset, contract or unused copy), its number of levels and the preset it was copied from. To make a scale, type a name in the add row and, if you want a start, choose "Copy levels from preset": the new scale arrives with that preset's levels. Click a scale's name to rename it in place; presets are read-only and a refused edit says so. Choose a scale's level count to open its levels: rank, name, description, response hours and colour, each edited in place, with an add row at the foot. Ranks run 1 to 5 and each rank is used once, so a scale holds at most 5 levels; a repeated or out-of-range rank is refused with its reason. Levels are ordered by rank, so change the rank number to reorder them. A preset, a contract's own scale, or a level a defect uses, cannot be deleted. Which scale a contract uses is still set on the contract.

## Defect categories

A contract can ask technicians to give each defect a category as well as a severity, for example Equipment Reliability, Statutory Compliance, Non-Conformance, Safety Related or Recommendations. SARA creates no category list by itself; a contract without one has no category column anywhere.

To switch it on:

1. In Setup, open Value lists and add a list (for example key `defect_categories`, name Defect categories) holding the categories, one item each, in the order you want them offered.
2. Open the contract in the admin and pick that list in Defect category list. Save.

From the next copy on, the round workbook has a Defect category column after the severity, with the list as its dropdown. A completed workbook import offers Defect category as a round result column to map. On the return review a category that is not on the list is a bad value, and the fix form on the exception offers the list to pick from; a blank category is allowed. The category shows on the defect panel, in the defect admin and as a Defect category source in customer report templates. A contract with no list ignores any category in a return.
