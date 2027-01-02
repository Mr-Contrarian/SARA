# Rate Card

## Overview

The rate card holds a contract's prices. Every priced thing SARA reports on, whether a routine service per asset or a remedial item quoted after a defect, looks its price up here. There are two kinds of line. A service line prices routine maintenance and has an asset class, a frequency and an optional variant. A remedial line prices a one-off supply or install item and has an asset class but no frequency. Labour and parts markup are covered on the Labour Card page.

## Rate lines

Each line is identified by contract, kind, asset class, frequency and variant. Fields you fill in:

1. Kind: Service or Remedial.
2. Asset class: the class the price applies to, from the Class Library.
3. Frequency: for service lines only, for example 6M or 12M. Leave it blank on remedial lines.
4. Variant: optional text such as Small or Large, used when the contract prices the same class differently by size or type. Some classes are flagged as needing a variant; for those, each asset carries one and you need a line per variant.
5. Unit price: dollars, two decimal places.
6. Description: optional note, up to 300 characters.
7. SOR code: optional, the customer's schedule-of-rates code for the line (up to 50 characters). It is copied onto each billing line, shown after the class in the billing CSV, and used by the Billing summary customer template. A rate line has one SOR code; changing it does not change billing lines already written.

Entering the same combination twice is refused, so correct the existing line instead. A missing rate is never treated as zero: the reports list the asset as an exception so the gap is seen and fixed.

Worked example: for the fictional Demo Contract, the coordinator adds a service line for the class "Dome camera", frequency 6M, variant Small, unit price 12.50, then a second line for 12M at 18.00. A later round with a Small dome camera on the 6M cycle is priced at 12.50. A Large one finds no line and shows as an exception.

## Using the rate lines screen

Open Contracts, then Rate lines. Filter by contract, then fill in the add row at the foot (contract, kind, class, frequency, variant, unit price, SOR code, description) and press Add. Click a cell to change it in place; a refused value shows its reason on the cell and keeps the old value. Delete a row only when nothing refers to it.
