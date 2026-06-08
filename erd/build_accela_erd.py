"""Render Accela schema dump into browsable per-schema ERD pages.

Reads:
  erd/accela_schema.json  (produced by erd/dump_accela_schema.py)

Writes:
  erd/accela_index.md           - top-level index of schemas
  erd/accela_<schema>.md        - one page per database schema

The HTML siblings are then produced by `erd/build_md_pages.py`.

Per-schema page layout:
  - Schema-level stats (table count, total rows)
  - One or more Mermaid ER diagrams (split if the schema is too dense to
    render legibly in a single diagram)
  - A summary table listing every table with row + column counts and PK
  - Collapsible per-table detail sections with columns, types, PK/FK
    flags, and the domain-value enumeration produced in Phase B
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ERD = Path(__file__).resolve().parent
sys.path.insert(0, str(ERD))
from build_erd import mermaid_safe, trim_type  # noqa: E402

SCHEMA_JSON = ERD / "accela_schema.json"

# Maximum tables in a single Mermaid block before we split. Mermaid handles
# more than this technically, but the rendered diagram becomes unreadable
# past ~30-40 entities.
MAX_TABLES_PER_DIAGRAM = 40

# Column-name patterns that imply a foreign-key relationship even when not
# declared in sys.foreign_keys. Civic Platform often omits explicit FKs.
# Conservative: column ends in "_ID" or "Id" and another table's PK matches.
# (Not used in this first pass - declared FKs only - but documented here
# as a future enhancement.)
DOMAIN_PREVIEW_VALUES = 8  # how many enumerated values to inline in the
                            # per-column row of the table-detail section


# ─────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────


def safe_filename(schema: str) -> str:
    """File-safe form of a schema name. Periods + spaces become underscores."""
    return re.sub(r"[^A-Za-z0-9_]", "_", schema)


def fmt_int(n) -> str:
    """1234567 -> '1,234,567'; None -> '—'."""
    if n is None:
        return "—"
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return str(n)


def pk_mark(col: dict, pk_set: set) -> str:
    return "✓" if col["name"] in pk_set else ""


def col_type_str(col: dict) -> str:
    return trim_type(col["type"], col.get("max_len"))


def fk_target(col: dict, fks_out: list[dict]) -> str:
    """If `col` is a parent column in a declared FK, return the ref target."""
    for fk in fks_out:
        if fk["parent_column"] == col["name"]:
            return fk["ref"]
    return ""


def render_domain_cell(col: dict) -> str:
    """Build the markdown cell content for the Domain column."""
    status = col.get("domain_status")
    if status is None:
        return ""
    if status.startswith("skipped"):
        if status == "skipped_max_length":
            return "_max-length text_"
        if status.startswith("skipped_type_"):
            return f"_{status.split('_', 2)[2]}_"
        return f"_{status}_"
    if status.startswith("high_cardinality"):
        return "_high cardinality_"
    if status.startswith("error"):
        return "_error_"
    # We have enumerated values.
    values = col.get("domain_values") or []
    if not values:
        return ""
    parts = []
    for v in values[:DOMAIN_PREVIEW_VALUES]:
        val_text = "(null)" if v["value"] is None else str(v["value"])
        # Escape pipe characters for markdown tables.
        val_text = val_text.replace("|", "\\|")
        parts.append(f"{val_text} ({fmt_int(v['count'])})")
    if len(values) > DOMAIN_PREVIEW_VALUES:
        parts.append(f"... +{len(values) - DOMAIN_PREVIEW_VALUES} more")
    suffix = (
        " _(100k sample)_" if status.startswith("sampled_") else ""
    )
    return "; ".join(parts) + suffix


def distinct_cell(col: dict) -> str:
    dc = col.get("distinct_count")
    if dc is None:
        return ""
    return fmt_int(dc)


# ─────────────────────────────────────────
# Mermaid block(s) per schema
# ─────────────────────────────────────────


def chunk_tables_for_mermaid(tables: list[dict]) -> list[list[dict]]:
    """Split a schema's tables into chunks of at most MAX_TABLES_PER_DIAGRAM
    that try to keep FK-connected tables together. First pass: walk the FK
    graph and emit weakly-connected components; if any component exceeds
    the limit, split alphabetically. Lone tables get packed into chunks at
    the end."""
    if len(tables) <= MAX_TABLES_PER_DIAGRAM:
        return [tables]

    by_name = {t["name"]: t for t in tables}
    # Build adjacency (within this schema only).
    adj: dict[str, set[str]] = defaultdict(set)
    for t in tables:
        for fk in t.get("foreign_keys_out", []):
            ref_name = fk["ref"].split(".", 1)[1]
            if ref_name in by_name:
                adj[t["name"]].add(ref_name)
                adj[ref_name].add(t["name"])

    # Connected components.
    seen: set[str] = set()
    components: list[list[str]] = []
    for t in tables:
        if t["name"] in seen:
            continue
        stack = [t["name"]]
        comp: list[str] = []
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            comp.append(cur)
            stack.extend(adj[cur] - seen)
        components.append(sorted(comp))

    # Pack components into chunks ≤ MAX_TABLES_PER_DIAGRAM.
    components.sort(key=len, reverse=True)
    chunks: list[list[str]] = []
    for comp in components:
        if len(comp) > MAX_TABLES_PER_DIAGRAM:
            # Single big component - split alphabetically.
            for i in range(0, len(comp), MAX_TABLES_PER_DIAGRAM):
                chunks.append(comp[i:i + MAX_TABLES_PER_DIAGRAM])
            continue
        placed = False
        for ch in chunks:
            if len(ch) + len(comp) <= MAX_TABLES_PER_DIAGRAM:
                ch.extend(comp)
                placed = True
                break
        if not placed:
            chunks.append(list(comp))

    return [[by_name[n] for n in ch] for ch in chunks]


def mermaid_block(tables: list[dict], fks: list[dict]) -> str:
    """Render an erDiagram Mermaid block for the given tables only."""
    names = {t["name"] for t in tables}
    lines = ["```mermaid", "erDiagram"]
    for t in tables:
        ent = mermaid_safe(t["name"])
        pks = set(t.get("primary_key") or [])
        lines.append(f"    {ent} {{")
        for c in t["columns"]:
            typ = mermaid_safe(c["type"])
            marker = " PK" if c["name"] in pks else ""
            lines.append(f"        {typ} {mermaid_safe(c['name'])}{marker}")
        lines.append("    }")
    for fk in fks:
        parent_schema, parent_name = fk["parent"].split(".", 1)
        ref_schema, ref_name = fk["ref"].split(".", 1)
        if parent_name not in names or ref_name not in names:
            continue
        p = mermaid_safe(parent_name)
        r = mermaid_safe(ref_name)
        lines.append(
            f"    {r} ||--o{{ {p} : "
            f"\"{fk['parent_column']} -> {fk['ref_column']}\""
        )
    lines.append("```")
    return "\n".join(lines)


# ─────────────────────────────────────────
# Per-schema page
# ─────────────────────────────────────────


def render_schema_page(
    schema: str,
    tables: list[dict],
    fks: list[dict],
) -> str:
    """Build the markdown body for one schema's page."""
    total_rows = sum((t.get("row_count") or 0) for t in tables)
    view_count = sum(1 for t in tables if "VIEW" in (t.get("type") or ""))
    base_count = len(tables) - view_count

    lines: list[str] = []
    lines.append(f"# Accela schema: `{schema}`")
    lines.append("")
    lines.append(
        f"{base_count} tables · {view_count} views · "
        f"{fmt_int(total_rows)} total rows."
    )
    lines.append("")
    lines.append("[← back to Accela index](accela_index.md)")
    lines.append("")

    # ── ERD ──
    lines.append("## ERD")
    lines.append("")
    chunks = chunk_tables_for_mermaid(tables)
    if len(chunks) == 1:
        lines.append(mermaid_block(chunks[0], fks))
    else:
        lines.append(
            f"This schema has {len(tables)} tables. Diagrams below are "
            f"split into {len(chunks)} groups (FK-connected components "
            f"grouped where possible)."
        )
        lines.append("")
        for i, ch in enumerate(chunks, 1):
            summary = (
                f"Diagram {i}/{len(chunks)} — {len(ch)} tables "
                f"({', '.join(t['name'] for t in ch[:3])}"
                f"{'...' if len(ch) > 3 else ''})"
            )
            lines.append(f"<details><summary>{summary}</summary>")
            lines.append("")
            lines.append(mermaid_block(ch, fks))
            lines.append("")
            lines.append("</details>")
            lines.append("")

    # ── Summary table ──
    lines.append("## Tables")
    lines.append("")
    lines.append("| Table | Type | Rows | Cols | PK |")
    lines.append("|---|---|---:|---:|---|")
    for t in sorted(tables, key=lambda x: x["name"].lower()):
        pk = ", ".join(t.get("primary_key") or []) or "—"
        ttype = "view" if "VIEW" in (t.get("type") or "") else "table"
        anchor = safe_filename(t["name"]).lower()
        lines.append(
            f"| [{t['name']}](#{anchor}) | {ttype} | "
            f"{fmt_int(t.get('row_count'))} | {len(t['columns'])} | {pk} |"
        )
    lines.append("")

    # ── Per-table detail ──
    lines.append("## Table detail")
    lines.append("")
    # Group FKs by parent for lookup.
    fks_by_parent: dict[str, list[dict]] = defaultdict(list)
    for fk in fks:
        fks_by_parent[fk["parent"]].append(fk)

    for t in sorted(tables, key=lambda x: x["name"].lower()):
        qname = f"{schema}.{t['name']}"
        anchor_id = safe_filename(t["name"]).lower()
        lines.append(f'<a id="{anchor_id}"></a>')
        lines.append(f"### {t['name']}")
        lines.append("")
        ttype = "view" if "VIEW" in (t.get("type") or "") else "table"
        lines.append(
            f"`{qname}` · {ttype} · {fmt_int(t.get('row_count'))} rows · "
            f"{len(t['columns'])} columns · PK: "
            f"{', '.join(t.get('primary_key') or []) or '—'}"
        )
        lines.append("")
        lines.append(
            "| Column | Type | Null | PK | FK → | Distinct | Domain |"
        )
        lines.append("|---|---|---|---|---|---:|---|")
        pk_set = set(t.get("primary_key") or [])
        fks_out = fks_by_parent.get(qname, [])
        for c in sorted(t["columns"], key=lambda x: x.get("ordinal", 0)):
            null = "yes" if c.get("nullable") else "no"
            fk = fk_target(c, fks_out)
            lines.append(
                f"| {c['name']} | {col_type_str(c)} | {null} | "
                f"{pk_mark(c, pk_set)} | {fk} | "
                f"{distinct_cell(c)} | {render_domain_cell(c)} |"
            )
        lines.append("")

    return "\n".join(lines)


# ─────────────────────────────────────────
# Index page
# ─────────────────────────────────────────


def render_index_page(by_schema: dict[str, list[dict]]) -> str:
    grand_tables = sum(len(v) for v in by_schema.values())
    grand_rows = sum(
        (t.get("row_count") or 0)
        for v in by_schema.values() for t in v
    )

    lines: list[str] = []
    lines.append("# Accela Database Inventory")
    lines.append("")
    lines.append(
        f"Dumped {datetime.now().date().isoformat()}. "
        f"{len(by_schema)} schemas · {fmt_int(grand_tables)} tables · "
        f"{fmt_int(grand_rows)} total rows."
    )
    lines.append("")

    lines.append("## Schemas")
    lines.append("")
    lines.append("| Schema | Tables | Views | Rows | Page |")
    lines.append("|---|---:|---:|---:|---|")
    for schema in sorted(by_schema.keys()):
        ts = by_schema[schema]
        v = sum(1 for t in ts if "VIEW" in (t.get("type") or ""))
        b = len(ts) - v
        rs = sum((t.get("row_count") or 0) for t in ts)
        page_name = f"accela_{safe_filename(schema)}.md"
        lines.append(
            f"| `{schema}` | {fmt_int(b)} | {fmt_int(v)} | "
            f"{fmt_int(rs)} | [{page_name}]({page_name}) |"
        )
    lines.append("")

    lines.append("## How this was built")
    lines.append("")
    lines.append(
        "- Schema dump: `python erd/dump_accela_schema.py`"
    )
    lines.append(
        "- Domain values are enumerated for any column with ≤ 100 distinct "
        "values; tables over 500,000 rows were sampled from the first "
        "100,000 rows. See the `Domain` column on each table page for "
        "per-column status (a `(100k sample)` tag is added where sampling "
        "applied)."
    )
    lines.append(
        "- ERD pages: `python erd/build_accela_erd.py`"
    )
    lines.append(
        "- HTML siblings: `python erd/build_md_pages.py`"
    )
    lines.append("")

    return "\n".join(lines)


# ─────────────────────────────────────────
# Main
# ─────────────────────────────────────────


def main() -> None:
    if not SCHEMA_JSON.exists():
        raise SystemExit(
            f"{SCHEMA_JSON} not found. Run `python erd/dump_accela_schema.py` "
            f"first."
        )

    schema = json.loads(SCHEMA_JSON.read_text(encoding="utf-8"))
    by_schema: dict[str, list[dict]] = defaultdict(list)
    for t in schema["tables"]:
        by_schema[t["schema"]].append(t)

    fks = schema["foreign_keys"]
    # FKs scoped to each schema (both endpoints in the same schema).
    fks_by_schema: dict[str, list[dict]] = defaultdict(list)
    for fk in fks:
        p_sch = fk["parent"].split(".", 1)[0]
        r_sch = fk["ref"].split(".", 1)[0]
        if p_sch == r_sch:
            fks_by_schema[p_sch].append(fk)
        else:
            # Cross-schema FK - attach to both schemas so it shows up.
            fks_by_schema[p_sch].append(fk)
            fks_by_schema[r_sch].append(fk)

    # Index page.
    idx_path = ERD / "accela_index.md"
    idx_path.write_text(render_index_page(by_schema), encoding="utf-8")
    print(f"Wrote {idx_path.name}")

    # Per-schema pages.
    for schema_name, tables in by_schema.items():
        out_path = ERD / f"accela_{safe_filename(schema_name)}.md"
        body = render_schema_page(
            schema_name, tables, fks_by_schema.get(schema_name, [])
        )
        out_path.write_text(body, encoding="utf-8")
        print(f"Wrote {out_path.name} ({len(tables)} tables)")

    print(f"\n{1 + len(by_schema)} pages rendered.")


if __name__ == "__main__":
    main()
