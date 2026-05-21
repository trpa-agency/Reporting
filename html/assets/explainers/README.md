# Dashboard explainer content

Markdown narrative for the editorial layer of each dashboard. Page content, not data.

## Convention

```
html/assets/explainers/<dashboard-slug>/<commodity-or-section>.md
```

One subfolder per dashboard. Filename matches the dashboard's internal key for the section the explainer describes (e.g., `residential_bonus_units.md` matches the commodity key `residential_bonus_units` in `allocation-tracking.html`'s Pool Balances tab).

Co-located under `html/assets/` so the `html/` folder is self-contained: every runtime dependency a dashboard fetches lives inside `html/`, which lets the folder be served (or renamed and served) on its own without reaching up to the repo root.

## Loading

Dashboards fetch the markdown at runtime and render via [marked](https://github.com/markedjs/marked) (CDN). Standard h3/p/a output styles automatically against the existing `.explainer` CSS.

## Editing

These files are intentionally easy to edit without touching JS. The analyst or any content owner can update the markdown directly and the dashboard picks it up on next load (no rebuild). Avoid em-dashes per repo convention.

## Current set

| Dashboard | Folder | Sections |
|---|---|---|
| allocation-tracking.html | `pool-balance-cards/` | `residential.md`, `residential_bonus_units.md`, `commercial_floor_area.md`, `tourist_accommodation_units.md` (all four carry full analyst-authored content). Consumed by both the Allocation Tracking tab's commodity-tile popovers and the Pool Balances tab's commodity-aware explainer panel. |
| tahoe-development-tracker.html | `tahoe-development-snapshot/` | `existing.md`, `banked.md`, `reserved.md`, `available.md` (one per section-title popover) |
