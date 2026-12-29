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
