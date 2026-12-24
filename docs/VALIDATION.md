# Validation

Project tuning for the `trpa-data-validation` skill. The skill reads this file on every run. Edit it here, not in the skill.

**Pipeline:** `parcel_development_history_etl/` (Parcel Development History: residential units, TAUs, CFA by APN and year, 2012 to 2025)
**Project lead:** <to confirm>
**Summary readers:** <to confirm: TRPA leadership for the cumulative accounting report?>
**Last tuned:** 2026-12-03 (first draft from the repo; open items below)

## Expected values

The published layer is the system of record: `Cumulative_Accounting/MapServer/0` on maps.trpa.org. Every run must match the analyst's raw CSVs in `data/raw_data/` year by year, measured from the raw files, not from the ETL's own deduplicated frame.

| Number | Expected | Tolerance | Source of the expectation |
|---|---|---|---|
| Residential units, 2025 | 49,019 | 0 | Raw `Final2026_Residential.csv` and the published layer, Dec. 3, 2026 |
| Residential units, 2012 | 47,550 | 0 | Same |
| TAUs, 2025 | 10,761 | 0 | Raw `Final2026_TAUs.csv` and the published layer |
| CFA square feet, 2025 | 6,583,769 | 0 | Raw `Final2026_CFA.csv` and the published layer |
| Lost APNs left unresolved after S03 | 0 | 0 | Methods.md, Apr. 15, 2026 run |
| Duplicate APN and year rows in the output | 0 | 0 | Methods.md |

## Year over year

**Flag changes larger than:** 1 percent for residential units (the series moves 0.1 to 0.4 percent a year), 2 percent for TAUs and CFA.
**Expected changes:**
- TAUs fall 145 in 2024 and 208 in 2025. <to confirm: conversions, banking, or retirements?>

## Sources of truth

| Input | Must match | Key | Tolerance |
|---|---|---|---|
| Residential units by year | Raw `Final2026_Residential.csv` totals | year | 0 |
| TAUs and CFA by year | Raw `Final2026_TAUs.csv`, `Final2026_CFA.csv` totals | year | 0 |
| Output layer | `Cumulative_Accounting/MapServer/0` | APN, YEAR | 0 per year |
| Parcel geometry and APNs | `AllParcels/MapServer`, layers in `YEAR_LAYER` | APN | |

## Known exceptions

- **El Dorado APN format changes in 2018.** Before 2018 El Dorado APNs are `NNN-NNN-NN`; from 2018 on they are `NNN-NNN-NNN`. Verified on the published layer: zero departures either way.
- **PARCEL_SPLIT and PARCEL_NEW lost APNs** (515 and 63 as of Apr. 15, 2026) are remapped by genealogy or the S03 crosswalk. They are not errors while the year totals match the raw CSV.
- **TOWN_CENTER is null for parcels outside a town center** (817,422 of 855,301 published rows). The null means "not in a town center", not "unknown". `QA_Spatial_Completeness` flags it at 95.5 percent; that flag is expected.
- **FC_NATIVE rows** (about 5,870): SOURCE_FC has units the CSV lacks. By design the CSV wins and these write 0. They are omission candidates for the analyst, not ETL errors.

## Tests

Proposed in the Dec. 3, 2026 report; none decided yet.

| Test | Asserts | Behavior | Decided |
|---|---|---|---|
| Raw CSV totals equal output totals | Year sums from the raw CSVs equal the output layer, for all three commodities | <fail / warn / log> | |
| Units removed by dedup are counted | The S02 deduplications report units removed, not only rows | | |
| Published layer matches local run | Year totals in the output feature class equal the published layer | | |
| APN format by county and year | El Dorado 2-digit before 2018 and 3-digit after, Washoe and Carson 2-digit, Douglas 4 segment | | |
| No interior blanks in the raw CSV | A blank year between two years with values is reported | | |

## Edge cases

Proposed in the Dec. 3, 2026 report; none marked yet.

| Scenario | Realistic | Covered by |
|---|---|---|
| Same parcel under two APN spellings, both with units | | |
| A service year layer returns a capped page of features | | |
| The analyst renames the year columns away from "Final" | | S02 raises an error already |
| A genealogy chain loops (A to B, B to A) | | |
| A parcel merge where both old APNs carry units | | |

## Open items

- Project lead and summary readers.
- Whether 036-380-024 is 1 unit or 2 in 2018 to 2025 (see the Dec. 3, 2026 report, finding 1).
- The reason for the 2024 and 2025 TAU decline.
