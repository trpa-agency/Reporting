# Data validation: Parcel Development History (residential units pipeline)

**Date:** 2026-12-03
**Reviewed by:** TRPA GIS with Claude, using the `trpa-data-validation` skill
**Repo and commit:** Reporting, branch MTB-Edits, d0b165d
**Scope:** `parcel_development_history_etl/` steps S02, S02b, S04, and S06; the raw analyst CSVs in `data/raw_data/`; the QA mirrors in `data/qa_data/`; and the published layer `Cumulative_Accounting/MapServer/0`. The ETL was not re-run; the local feature class was not opened (no arcpy in this run).

## For the project lead

**Can these numbers go out?** Yes, from the published layer, with one caveat.

The published residential, tourist, and commercial totals match the analyst's spreadsheets exactly in every year from 2012 to 2025: 47,550 residential units in 2012 rising to 49,019 in 2025, 10,761 tourist units, and 6.58 million square feet of commercial floor area in 2025. The earlier gap between the spreadsheet and the mapped data for 2023 to 2025 is closed.

The caveat: one El Dorado parcel was listed twice in the spreadsheet under two spellings of its parcel number. The published layer was corrected by hand on May 22, 2026 to count both entries (2 units), but the pipeline's code still counts only one. If the pipeline runs again before that is fixed, it will quietly drop 1 unit from every year from 2018 to 2025, and the pipeline's own check will still say everything balances. Someone needs to decide whether that parcel has 1 unit or 2, and the code and spreadsheet need to agree with that answer before the next run.

The pipeline's "high null rate" warning on town centers is not a data problem: a blank town center means the parcel is outside a town center.

| Number | This run | Expected | Last year | Status |
|---|---|---|---|---|
| Residential units, 2025 (published) | 49,019 | 49,019 (raw CSV) | 48,812 | Likely correct |
| Residential units, 2025 (local QA table, Apr. 24) | 49,018 | 49,019 | 48,811 | Definite error, finding 1 |
| Tourist accommodation units, 2025 | 10,761 | 10,761 | 10,969 | Likely correct; decline to explain |
| Commercial floor area, 2025 (sq ft) | 6,583,769 | 6,583,769 | 6,592,958 | Likely correct |

## Findings

| # | Confidence | Area | Finding | Evidence | Suggested fix |
|---|---|---|---|---|---|
| 1 | Definite error | Code | S02 resolves duplicate APN and year rows with `max`, which drops real units when both spellings carry units. The published layer was hand edited to the sum, so a re-run will undo that edit. | Raw CSV rows 18766 (`036-380-024`, 1 unit 2018 to 2025) and 18770 (`036-380-24`, 1 unit 2012 to 2025). `s02_load_csv.py` EL split-format dedup keeps max. Published layer has 2 units for `036-380-024`, 2018 to 2025, `last_edited_date` May 22, 2026. Local `QA_Units_By_Year` is 1 below the raw CSV in each of those 8 years. | Decide 1 or 2 units. Then either fix the CSV to one row (the action `QA_APN_Format_Collision` already recommends) or change the dedup to sum when both forms carry units. Re-run and confirm totals equal the raw CSV. |
| 2 | Definite error | Code | The residential check in S06 compares the output to the ETL's own deduplicated frame, not to the raw CSV, so units lost in S02 cannot show up as a difference. TAU and CFA are checked against the raw files; residential is not. | `s06_qa.py` line 490 sums `df_csv` (post-dedup); lines 79 to 96 read raw CSVs for TAU and CFA. Diff is 0 in `QA_Units_By_Year` while the raw total is 1 higher, 2018 to 2025. | Compute `CSV_Total` for residential from the raw wide CSV, as `_load_wide_csv_totals` already does for TAU and CFA. |
| 3 | Likely error | Code | S02 logs how many duplicate rows it removes but not how many units, so the loss in finding 1 never appears in the log. | `s02_load_csv.py`, both dedup blocks log `n_dupes` only. | Log the unit difference before and after each dedup, and warn when it is not zero. |
| 4 | Likely error | Data | 10,913 blank cells in the raw residential CSV are turned into 0 without a count. 9,186 are leading (the parcel did not exist yet), 372 trailing, and 11 are blanks between two years that have values. 96 APNs are blank in every year. | Profiler on the melted CSV; `pd.to_numeric(errors="coerce").fillna(0)` in S02. Interior examples: `123-131-05`, `115-030-098`, `115-030-097`, `125-491-10`, `029-620-16`. | Log the blank count. Send the 11 interior blanks and the 96 all-blank APNs to the analyst: is blank 0, unknown, or "parcel did not exist"? |
| 5 | Likely error | Data | Two Washoe APNs in the 2013 service layer have no dashes: `12315208` (1 unit) and `12313325` (0 units). The unit is counted, under a malformed APN. | Published layer, YEAR 2013; `QA_County_APN_Format` flags them. Raw CSV has `123-152-08` with 1 unit in every year. | Fix the APN in the 2013 AllParcels layer (send to the parcel service team); confirm `12315208` is `123-152-08`. |
| 6 | Likely error | Docs | Methods.md, the S02 docstring, and `csv_known_issues.md` name input files that are no longer used (`ExistingResidential_2012_2025_unstacked.csv`, `TouristUnits_2012to2025.csv`, `CommercialFloorArea_2012to2025.csv`). `config.py` reads `Final2026_*.csv`. | `config.py` `CSV_PATH`, `TOURIST_UNITS_CSV`, `COMMERCIAL_SQFT_CSV`. | Update Methods.md and the docstring, including the pre-run checklist. |
| 7 | Likely error | Data | 5 published rows have a null JURISDICTION. | Published layer, `JURISDICTION IS NULL`. | Check whether S01c's CLOSEST fallback missed them. |
| 8 | Likely correct | Source match | Residential, TAU, and CFA totals on the published layer equal the raw CSVs in all 14 years. | Year sums from the service against the raw CSV (residential) and `QA_TAU_By_Year`, `QA_CFA_By_Year` (both read raw files). | none |
| 9 | Likely correct | Conventions | APN format on the published layer: El Dorado 2-digit before 2018 and 3-digit from 2018, zero exceptions; Placer, Douglas, and Carson City clean; no null, blank, or padded APNs. | Count queries against `Cumulative_Accounting/MapServer/0`, 855,301 rows. | none |
| 10 | Likely correct | Data | The TOWN_CENTER null rate (817,422 of 855,301 published rows) means "not in a town center". It is not missing data. | Distinct values are 12 town center names plus null; no blanks or spaces. | Stop flagging it in `QA_Spatial_Completeness`, or add a yes or no field. |
| 11 | Likely correct | Year over year | Residential units grow 0.1 to 0.4 percent a year with no jumps. The largest gains are 2025 (+207) and 2020 (+194). | Profiler on the raw CSV. | none |

## Year over year

| Year | Residential (raw CSV) | Change | TAUs | Change |
|---|---|---|---|---|
| 2012 | 47,550 | | 11,180 | |
| 2013 | 47,604 | +54 | 11,175 | -5 |
| 2014 | 47,716 | +112 | 11,175 | 0 |
| 2015 | 47,804 | +88 | 11,153 | -22 |
| 2016 | 47,872 | +68 | 11,108 | -45 |
| 2017 | 47,944 | +72 | 11,139 | +31 |
| 2018 | 48,011 | +67 | 11,156 | +17 |
| 2019 | 48,101 | +90 | 11,150 | -6 |
| 2020 | 48,295 | +194 | 11,150 | 0 |
| 2021 | 48,425 | +130 | 11,094 | -56 |
| 2022 | 48,524 | +99 | 11,107 | +13 |
| 2023 | 48,626 | +102 | 11,114 | +7 |
| 2024 | 48,812 | +186 | 10,969 | -145 (-1.3 percent) |
| 2025 | 49,019 | +207 | 10,761 | -208 (-1.9 percent) |

The TAU decline in 2024 and 2025 is the only movement past 1 percent. It is not explained in the repo.

## Claims checked

| Claim | Where it is made | Code | Result |
|---|---|---|---|
| "Annual deficit 0 units, all 14 years" | Methods.md, Apr. 15, 2026 | `s06_qa.py` 489 to 496 | True of the published layer; the local check cannot prove it (finding 2) |
| "Duplicates resolved by keeping the max unit count" is safe because one form is 0 | `s02_load_csv.py` comment | EL split-format dedup | False for `036-380-024` (finding 1) |
| "Conflict-skip prevents double-counting" | Methods.md, S02b | `_apply_vectorized` | True: skipped rows keep the old APN and S03 sums them onto the target |
| "CSV is sole authority for Residential_Units" | Methods.md, S04 | not re-read in this run | Not checked |
| Input file names | Methods.md, S02 docstring | `config.py` | False (finding 6) |

## Tests

Proposed; to be decided. Each should read paths from `config.py` and run against the output feature class and the raw CSVs.

1. Raw CSV year totals equal output year totals, for all three commodities. Catches findings 1 and 2.
2. The units removed by each S02 deduplication are zero, or equal a reviewed list. Catches finding 1 before it reaches the output.
3. Local output year totals equal the published layer. Catches a re-run that undoes a hand edit.
4. APN format by county and year, as in finding 9.
5. Interior blanks in the raw CSV are reported. Catches finding 4.

## Edge cases

Proposed; mark each realistic or not in `docs/VALIDATION.md`.

1. The same parcel under two APN spellings, both with units (it happened: finding 1).
2. A year layer of AllParcels returns a capped page because pagination broke, so S01 builds a short year.
3. The analyst renames the year columns away from "Final". S02 already raises an error.
4. A genealogy chain that loops (A to B, then B to A in a later year).
5. A merge where both old APNs carry units and the successor has none. S02b skips the second remap and S03 sums it; worth a test because it depends on run order.

## Not checked

- The local feature class `C:\GIS\ParcelHistory.gdb\Parcel_Development_History`: not opened (no arcpy in this run). The published layer stood in for it.
- S03, S04, S04b, and S05 code beyond the claims above.
- `QA_Unit_Reconciliation` DISAGREE and FC_NATIVE rows: these are known analyst review items in `csv_known_issues.md`, not re-scored here.
- `validation.py` (the PHANTOM, DROPOUT, GENEALOGY, and UNVERIFIED flags): its service URLs are still empty in `config.py`, so PHANTOM and UNVERIFIED cannot run.
