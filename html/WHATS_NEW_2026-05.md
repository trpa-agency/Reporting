# Cumulative Accounting Dashboards · What's New & Addressed
*May 11-18, 2026 review cycle*

## Layout options per dashboard (read this first)

Every dashboard with feedback exists in two variants. **Option A is the canonical
version shaped by your written feedback.** Option B (or C, on the Tracker) is the
layout I'd actually ship if it were my call. Both pull from the same live REST
data; the data is identical, only the framing differs.

| Dashboard | Option A — *what was asked for* | Option B/C — *what I'd ship* |
|---|---|---|
| **Tahoe Development Tracker** | 4-section layout (i Existing · ii Banked · iii Reserved, not constructed · iv Not reserved and not released) | **Option C**: 3 commodity-first hero tiles (RES / CFA / TAU) showing existing + pipeline composition, with Banked Development Rights as a separate 4-card section below |
| **Allocation Tracking** | 4 commodity rows × 5 cards (Total / Allocated / Jurisdiction / TRPA / Unreleased) | **Option B**: donut-chart overview per commodity that shows the part-of-whole relationship visually rather than as a number stack |
| **Pool Balance Cards** | "All Jurisdictions" card + per-jurisdiction cards + always-visible commodity-aware explainer panel | **Option B**: compact KPI hero strip (1M / 511K format) + commodity explainer on toggle hover |
| **Residential Additions by Source** | 5-source facet chart with Source Legend chips (hover for definitions) + combined-view toggle | **Option B**: facet-only view with From Bank + From Conversion grouped on the bottom row (visually adjacent to the To Bank + To Conversion removed-units charts below) + inline source strip |
| **Development History** | Year-over-year change bars per commodity (negative in brick for removals) | **Option B**: adds a cumulative trajectory area chart with honest y-axis dampening (CFA's 0.03% change reads as a subtle wobble, not a dramatic ridge) + year-over-year percent change in hover tooltips |

The internal review page (`review.html`) surfaces both variants for each dashboard
so you can pick a preference. If consensus lands on Option B/C for any of these,
the canonical file can be swapped without losing the A version (it moves to
`_archive/`). The public-facing entry point (`index.html`) only surfaces the
canonical Option A for each dashboard.

## What's new (since the last review)

### Tahoe Development Tracker
- Hero strip with three live basin totals (RES / CFA / TAU)
- 4-section structure (i / ii / iii / iv); all "as of 2025"
- Live Banked Development Rights from REST layer 9
- "Capacity" dropped from title; subtitle no longer references "Regional Plan totals"
- Section i links to Development History; section iii to Allocation Tracking
- Option C variant: commodity-first hero tiles + Banked Development Rights section

### Allocation Tracking
- 4 commodity rows × 5 cards (TAU has 4 — no Unreleased)
- Verbose total descriptions (e.g., "1987 RP provided 800,000 sq ft; 2012 RP added 200,000 for a total of 1,000,000")
- "Unreleased" pulled out as its own card (was rolled into TRPA pool)
- Added RBU (Residential Bonus Units) section
- "Static; not metered annually" sub-line removed (data restructure underway)
- Sankey + per-jurisdiction bar moved to a separate Deep Dive tab

### Pool Balance Cards
- New "All Jurisdictions" combined card; default-selected on load
- 4-commodity toggle: Residential Allocations · Residential Bonus Units · Commercial Floor Area · Tourist Bonus Units
- "Standalone" CFA group renamed "Unreleased"
- Commodity-aware explainer cards with full analyst-authored content for all 4 commodities (Residential / RBU / CFA / TAU; delivered May 18)
- Per-year released-vs-assigned metering chart in the residential detail drilldown

### Residential Additions by Source
- New Source Legend card at the top with hover tooltips for each of the 5 sources
- 5-source facet chart (redundant Total panel removed)
- Option B reorders the facet panels: Allocations / Bonus Units / Transfers on top row, From Bank + From Conversion on the bottom row (visually mirroring the To Bank + To Conversion removed-units charts below)
- "Residential units removed by year" sits in a single card with To Bank + To Conversion as side-by-side panels (shared y-axis for aligned zero lines)
- "Added Units This Year" KPI clarifies what 215 actually represents

### Development History (Option B variant is new)
- Cumulative-area chart with honest y-axis dampening (CFA's 0.03% change reads as a wobble, not a ridge)
- Year-over-year percent change in hover tooltips via customdata
- Edge-to-edge area fill, baseline-anchored

### Cross-cutting
- New decision-tree review page (`review.html`) with 7 audience-color-coded cards (for internal reviewers); public-facing landing (`index.html`) with 4 cards + photo hero for the trpa.gov embed
- Data architecture reference moved to `reference.html`
- Consistent Option A / B / C variant naming across all 5 dashboards
- Live Data badge + loading splash overlay on every dashboard
- WCAG title contrast fix (orange instead of blue on navy)
- ESRI dashboard links dropped (data is now in `development_history.html` locally)
- QA corrections to allocation balances now flow through REST layer 10 (no analyst xlsx needed)

## What's been addressed

| Round | Reviewer | Items | Addressed |
|---|---|---:|---:|
| May 11 (framing) | Dan Segan | 4 | 3 ✅ + 1 🟡 |
| May 14 ("Why look?") | Dan Segan | 14 | 13 ✅ + 1 🟡 |
| May 13 (round 1 detail) | Ken Kasman | 32 | 32 ✅ |
| May 15 (round 2 response) | Ken Kasman | 19 | 19 ✅ |
| May 16 (round 3) | Ken Kasman | 9 | 8 ✅ + 1 🟡 |
| **Total** | | **78** | **75 ✅ + 3 🟡 (96 percent)** |

Full per-item detail in `REVIEW_HISTORY_2026-05.md`. Zero items currently deferred.

## Still open (data-dependent backlog)

- Tracker: single "ground state" composite card per commodity (needs built + banked in one shape)
- Residential additions: per-year banked additions (units re-entering the pool from prior bankings)
- Pool-balance-cards: per-year metering chart on every card, not just the detail panel
- TRPA pool year-assignment timeline (needs new REST surface)
- Live Banked Development Rights on the Tracker (vs hardcoded snapshot; blocked on Layer 7 filter decision)
- Per-project Banked Development detail (no REST equivalent today)
- Net change KPI on residential-additions (added minus removed)

## Next milestones

- **Mon May 18:** Communications reviewer per `REVIEWER_BRIEF_2026-05.md`
- **Wed May 20:** publish target
- **TBD:** Ken's walkthrough of banked reconciliation findings + Layer 7 filter decision
