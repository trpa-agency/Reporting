# mockup/

Non-production exploration space for design changes under consideration. Mirrors
the `dist/` idea (a flat staging area) but for layouts and patterns being
evaluated *before* they get folded into `html/` and shipped through `dist/`.

## Why this folder exists

`html/` is the source of truth that production reads. Editing it directly to try
a new layout means:

- Existing reviewers see the change before consensus.
- Reverting is messy if the experiment touches several files.
- It's hard to A/B compare without spawning git branches.

`mockup/` solves that. Each experiment is a self-contained subfolder with the
files needed to render it, served right out of the repo. Show it to a
stakeholder, decide, then either fold it into `html/` and delete the experiment,
or just delete the experiment.

Tracked in git (unlike `dist/`, which is generated). That way commits capture
the design history and other reviewers can pull and open the same files.

## Layout convention

```
mockup/
  <experiment-name>/
    <files needed to render the variant>
  README.md  (this file)
```

Each subfolder is one experiment. Names are short kebab-case nouns describing
the design idea, not the dashboard. Good: `intro-banner/`, `related-views/`,
`compact-kpis/`. Avoid: `tracker-v2/`, `new-design/`, `mason-test/`.

Inside an experiment subfolder, file names match `html/` (no `-mockup` suffix or
similar). The folder *is* the variant marker.

## How to author an experiment

1. Copy the dashboards (or just the one) you want to change from `html/` into a
   new subfolder.
2. Rewrite asset and link paths so the files render from the new location:
   - `assets/...` -> `../../html/assets/...`  (share the canonical asset tree)
   - `index.html` cross-links -> `../../html/index.html`  (return to main menu)
   - Sibling dashboard links stay relative (`development_history.html` etc.)
     so within-experiment navigation stays self-contained.
3. Make your changes.
4. Open the file in a browser to verify it renders, popovers fire, charts load.
5. Commit. The folder name + commit message together tell the story.

## What's here today

### `intro-banner/`

Replaces the interactive `?` popover next to each dashboard title with a
**always-visible** intro callout block under the header. Same copy, different
exposure: no hover required.

Why: stakeholders flagged that important framing was hidden behind a hover
target most users never discover.

Files: `index.html`, plus the four public dashboards (`tahoe-development-tracker.html`,
`development_history.html`, `residential-additions-by-source.html`,
`allocation-tracking.html`). Each replaces the `.title-info` popover with an
`<aside class="intro-banner">` block. The allocation-tracking variant carries
**two** banners (one per tab panel) since each view has its own intro story.

### `related-views/`

Now that `Return to Main Menu` is in the header on every dashboard, the bottom
"Related views" footer feels redundant. This experiment tests promoting
cross-dashboard navigation to a **pill nav band** at the top of every page,
directly under the header, with the current dashboard's pill highlighted.

Why: top-of-page persistent nav is easier to find than a footer block, gives a
clearer "you are here" signal, and removes a section of bottom-page repetition.

Files: the four public dashboards, each with:
- A new `.dashboard-pills-band` CSS block + `<nav>` markup directly after
  `</header>`.
- The active pill marked `.active` + `aria-current="page"`.
- The legacy `.related-dashboards` footer block hidden via `display: none`
  (kept in markup so the diff to ship is purely additive - delete the legacy
  block in `html/` when promoting).

No experiment-level `index.html` here - the pill nav is the navigation, so any
of the four dashboards is a valid entry point. Use the production `html/start.html`
home as the launching point during review.

## Promoting an experiment

When an experiment is approved:

1. Apply the changes to the real files in `html/` (it's typically a small diff
   once you've already prototyped here).
2. Delete the experiment subfolder.
3. Rebuild `dist/` (`python scripts/stage_production.py`) so production picks up
   the change.
4. Commit with a message that references the experiment folder being retired.

If the experiment is rejected: just delete the subfolder. The git history
preserves what was tried.

## Not for

- Branding tweaks that touch every dashboard simultaneously - do those on a
  branch in `html/` instead, since the goal isn't to compare layouts.
- Bug fixes - those go straight to `html/`.
- Long-lived "alternative" pages - if a layout is approved as a permanent
  alternate, move it into `html/_archive/` (rejected variants) or promote it to
  `html/` proper.
