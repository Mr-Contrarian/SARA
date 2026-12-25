# Contract Builder

## Overview

A contract ties a client to its sites, locations, work order rules, rates and severity scale. In stage 1 you set these up in the admin screens linked from Setup. Everything is edited without code.

## Clients and contracts

Add a Client first (name and a unique code). Then add a Contract for that client: name, number, start and end dates, status, parts markup percentage, GST setting and the multi-frequency rule.

The multi-frequency rule decides what happens when one asset is due at several frequencies in the same round. "Higher frequency supersedes" bills only the highest; "Bill each frequency" bills all of them. "Require client ref" makes a client work order reference mandatory on rules.

An end date before the start date is refused.

## Sites and locations

Add the contract's Sites (name, code, address, access notes). Each site names its own four location levels, by default Building, Level, Area and Room; change the names on the site, or blank a name to leave that level unused. A Location fills levels 1 to 4 in order: only the first is required, and a level may not be filled after a blank one. The same combination cannot be entered twice for one site.
