#!/usr/bin/env python
"""Stage the public production subset of the TRPA development dashboards.

The dashboards are developed in this repo (Reporting/html/) but the live site
data.trpa.gov/regional-plan-tracking is driven by a separate production repo.
This routine copies just the public-facing files into a gitignored dist/ folder
and verifies that every internal link and asset resolves, so what you transfer
to production is exactly what is needed: no dev/audit artifacts, no broken links.
Self-contained folders listed in SUBTREES (e.g. the coming-soon placeholder) are
copied wholesale and verified too, so they no longer need a manual re-copy.

Usage:
    python scripts/stage_production.py            # clean rebuild of dist/
    python scripts/stage_production.py --check    # dry run: list + verify, no writes
    python scripts/stage_production.py --prod-base https://data.trpa.gov/regional-plan-tracking

Stdlib only; runs under arcgispro-py3 or any Python 3.9+.
"""
from __future__ import annotations

import argparse
import fnmatch
import posixpath
import re
import shutil
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Manifest: edit here when the public set changes.
# ---------------------------------------------------------------------------
REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "html"
DIST = REPO / "dist"

# The public production set: index + the four dashboards it links.
PROD_PAGES = [
    "index.html",
    "tahoe-development-tracker.html",
    "development_history.html",
    "residential-additions-by-source.html",
    "allocation-tracking.html",
]

# assets/ ships wholesale except source backups and dev-only docs.
# Patterns match against each file's name (any depth under assets/).
ASSET_EXCLUDES = ["*-original.*", "README.md"]

# Pages/dirs that deliberately stay internal. Used to sharpen the error message
# when a staged page links to one of them.
NON_PROD_PAGES = ["qa-change-rationale.html", "genealogy_solver/"]

# Self-contained subfolders copied wholesale into dist/ (e.g. the pre-launch
# placeholder). Each must carry its own assets so it can deploy standalone -
# relative links inside are resolved within the folder during verification.
SUBTREES = ["coming-soon"]

# Absolute dev-host base that must not appear in production copy (the social
# card meta tags point here today). Rewritten only when --prod-base is given.
DEV_BASE = "https://trpa-agency.github.io/Reporting/html/"

# ---------------------------------------------------------------------------
# Reference extraction
# ---------------------------------------------------------------------------
# href="..." / src="..." (real links/assets; must resolve).
ATTR_RE = re.compile(r"""(?:href|src)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
# Quoted relative paths to local assets in JS (fetch URLs, e.g. explainer .md).
JS_ASSET_RE = re.compile(r"""["']((?:\.\./)*assets/[^"']+)["']""", re.IGNORECASE)
# Quoted bare *.html in JS (e.g. a footerLink const). Heuristic, so a miss that
# isn't a real file is only a warning, not a hard error.
JS_PAGE_RE = re.compile(r"""["']((?:\.\./)*[\w-]+\.html)["']""", re.IGNORECASE)

SKIP_PREFIXES = (
    "http://", "https://", "//", "mailto:", "tel:", "data:", "#", "javascript:",
)


def _is_external(ref: str) -> bool:
    return ref.startswith(SKIP_PREFIXES)


def _clean(ref: str) -> str:
    return ref.split("#")[0].split("?")[0].strip()


def _resolve(page: str, ref: str) -> str:
    """POSIX-normalize a ref relative to the page's directory."""
    page_dir = posixpath.dirname(page)
    return posixpath.normpath(posixpath.join(page_dir, ref))


def _strip_comments(html: str) -> str:
    """Drop HTML/CSS/JS comments so explanatory prose that quotes a filename
    (e.g. a comment noting the public page omits the reference.html pointer)
    is not mistaken for a real link. Block comments only; the // line-comment
    rule guards against eating the // in https:// URLs."""
    html = re.sub(r"<!--.*?-->", " ", html, flags=re.DOTALL)   # HTML
    html = re.sub(r"/\*.*?\*/", " ", html, flags=re.DOTALL)    # CSS / JS block
    html = re.sub(r"(?<!:)//[^\n\"']*", " ", html)             # JS line (not URLs)
    return html


def extract_refs(html: str):
    """Return (must_resolve, maybe_page) sets of cleaned local references."""
    must, maybe = set(), set()
    for m in ATTR_RE.finditer(html):
        r = _clean(m.group(1))
        if r and not _is_external(r):
            must.add(r)
    for m in JS_ASSET_RE.finditer(html):
        r = _clean(m.group(1))
        if r and not _is_external(r):
            must.add(r)
    for m in JS_PAGE_RE.finditer(html):
        r = _clean(m.group(1))
        if r and not _is_external(r):
            maybe.add(r)
    # A page name inside an href="..." also matches the bare-page regex; drop
    # those so each reference is reported once (attrs take precedence).
    return must, (maybe - must)


# ---------------------------------------------------------------------------
# Staging
# ---------------------------------------------------------------------------
def _excluded_asset(name: str) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in ASSET_EXCLUDES)


def staged_assets() -> list[Path]:
    """Asset files (relative to SRC/assets) that pass the exclude filter."""
    src_assets = SRC / "assets"
    out = []
    for p in sorted(src_assets.rglob("*")):
        if p.is_file() and not _excluded_asset(p.name):
            out.append(p.relative_to(src_assets))
    return out


def staged_subtree_files() -> list[str]:
    """POSIX paths (relative to SRC) of every file under each SUBTREES folder."""
    out = []
    for sub in SUBTREES:
        src_dir = SRC / sub
        if not src_dir.is_dir():
            continue
        for p in sorted(src_dir.rglob("*")):
            if p.is_file():
                out.append(p.relative_to(SRC).as_posix())
    return out


def subtree_html_pages() -> list[str]:
    """The .html files inside the SUBTREES folders, verified like prod pages."""
    return [f for f in staged_subtree_files() if f.lower().endswith(".html")]


def staged_path_set() -> set[str]:
    """POSIX paths that will exist in dist/ (pages + assets + subtrees). Source
    of truth for verification, so --check and a real run share identical logic."""
    s = set(PROD_PAGES)
    for rel in staged_assets():
        s.add(posixpath.join("assets", rel.as_posix()))
    s.update(staged_subtree_files())
    return s


def write_dist(prod_base: str | None) -> tuple[int, int, int, int]:
    """Clean and populate dist/. Returns (pages, assets, subtree_files, total_bytes)."""
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    total = 0
    for page in PROD_PAGES:
        src = SRC / page
        dest = DIST / page
        shutil.copy2(src, dest)
        total += dest.stat().st_size

    n_assets = 0
    for rel in staged_assets():
        src = SRC / "assets" / rel
        dest = DIST / "assets" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        total += dest.stat().st_size
        n_assets += 1

    n_sub = 0
    for rel in staged_subtree_files():
        src = SRC / rel
        dest = DIST / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        total += dest.stat().st_size
        n_sub += 1

    if prod_base:
        base = prod_base.rstrip("/") + "/"
        for page in PROD_PAGES + subtree_html_pages():
            f = DIST / page
            html = f.read_text(encoding="utf-8")
            if DEV_BASE in html:
                f.write_text(html.replace(DEV_BASE, base), encoding="utf-8")

    return len(PROD_PAGES), n_assets, n_sub, total


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------
def verify(staged: set[str], prod_base: str | None):
    """Check every internal reference in each prod page against the staged set.
    Reads page CONTENT from SRC (source of truth) but resolves refs against the
    staged set, so links to non-shipped pages are caught. Returns (errors, warnings)."""
    errors, warnings = [], []
    for page in PROD_PAGES + subtree_html_pages():
        html = (SRC / page).read_text(encoding="utf-8", errors="replace")

        # Leftover absolute dev-host URLs (checked on the raw HTML: these live
        # in <meta> tags, not comments).
        if not prod_base and DEV_BASE in html:
            n = html.count(DEV_BASE)
            warnings.append(
                f"{page}: {n} absolute dev-host URL(s) -> {DEV_BASE}... "
                f"Pass --prod-base <url> to rewrite for production."
            )

        # Extract refs from comment-stripped HTML so prose that quotes a
        # filename is not treated as a link.
        must, maybe = extract_refs(_strip_comments(html))

        for ref in sorted(must):
            target = _resolve(page, ref)
            if target in staged:
                continue
            if any(target.rstrip("/") == n.rstrip("/") or target.startswith(n.rstrip("/") + "/")
                   for n in NON_PROD_PAGES):
                errors.append(
                    f"{page}: links to internal-only '{ref}'. "
                    f"Ship it (add to PROD_PAGES) or remove the link."
                )
            elif (SRC / target).exists():
                errors.append(
                    f"{page}: '{ref}' exists in html/ but was not staged. "
                    f"Add it to the manifest or remove the link."
                )
            else:
                errors.append(f"{page}: broken reference '{ref}' (no such file).")

        for ref in sorted(maybe):
            target = _resolve(page, ref)
            if target in staged:
                continue
            if (SRC / target).exists():
                errors.append(
                    f"{page}: JS reference '{ref}' points to a non-staged page. "
                    f"Ship it or remove the reference."
                )
            # else: likely a heuristic false positive (string literal, not a file).
    return errors, warnings


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def main() -> int:
    ap = argparse.ArgumentParser(description="Stage the public dashboard subset into dist/.")
    ap.add_argument("--check", action="store_true",
                    help="Dry run: list what would be staged and verify, but write nothing.")
    ap.add_argument("--prod-base", metavar="URL", default=None,
                    help="Rewrite the dev-host base URL to this production base in staged HTML.")
    args = ap.parse_args()

    if not SRC.is_dir():
        print(f"ERROR: source folder not found: {SRC}", file=sys.stderr)
        return 2

    staged = staged_path_set()
    assets = staged_assets()
    errors, warnings = verify(staged, args.prod_base)

    mode = "CHECK (dry run)" if args.check else "STAGE"
    print(f"=== stage_production: {mode} ===")
    print(f"source : {SRC}")
    print(f"output : {DIST}")
    print()
    print(f"Pages ({len(PROD_PAGES)}):")
    for p in PROD_PAGES:
        print(f"  + {p}")
    print(f"Assets ({len(assets)}):")
    for rel in assets:
        print(f"  + assets/{rel.as_posix()}")
    print()

    subtree_files = staged_subtree_files()
    if subtree_files:
        print(f"Standalone folders ({len(subtree_files)} files):")
        for rel in subtree_files:
            print(f"  + {rel}")
        print()

    if not args.check:
        pages, n_assets, n_sub, total = write_dist(args.prod_base)
        print(f"Staged {pages} pages + {n_assets} assets + {n_sub} standalone file(s) ({_human(total)}) -> {DIST}")
        if args.prod_base:
            print(f"Rewrote dev-host base -> {args.prod_base.rstrip('/')}/")
        print()

    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")

    if errors:
        print(f"\nFAILED: {len(errors)} error(s). Production set has broken or "
              f"non-shipped references; fix before transfer.")
        return 1
    print(f"\nOK: verification passed"
          + (f" ({len(warnings)} warning(s))" if warnings else "") + ".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
