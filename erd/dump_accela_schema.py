"""Dump the Accela permit-system SQL Server schema to JSON.

Two phases:

  Phase A - metadata (~1-2 min even at 3,000 tables):
    Tables / views, columns + types, primary keys, foreign keys, row counts.
    SQL is reused verbatim from `dump_corral_schema.py`.

  Phase B - domain-value profiling (slow; the time hog):
    For every (schema, table, column) tuple, probe distinct cardinality.
    If a column has <= 100 distinct values, enumerate every value + its
    count. If a column has more distinct values, just record the cardinality.
    For tables over 500k rows, sample TOP 100k before grouping so we don't
    scan huge audit tables in full.

Read-only by construction - every query is a SELECT and the engine is
configured ApplicationIntent=ReadOnly. Output is `erd/accela_schema.json`,
the input to `build_accela_erd.py`.

Resumability: partial output is written to `accela_schema.partial.json`
after each table. If interrupted, rerunning the script picks up where it
left off (skips tables already profiled). On full success, the partial is
renamed to `accela_schema.json`.

Run:
    python erd/dump_accela_schema.py                        # full dump
    python erd/dump_accela_schema.py --skip-domains         # metadata only
    python erd/dump_accela_schema.py --schemas dbo,accela   # filter schemas
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_accela import get_engine  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
OUT_JSON = OUT_DIR / "accela_schema.json"
PARTIAL_JSON = OUT_DIR / "accela_schema.partial.json"

# System / built-in schemas to skip entirely.
SKIP_SCHEMAS = {
    "sys", "INFORMATION_SCHEMA",
    "db_owner", "db_securityadmin", "db_accessadmin", "db_backupoperator",
    "db_ddladmin", "db_datareader", "db_datawriter",
    "db_denydatareader", "db_denydatawriter",
    "guest",
}

# Types we will not profile - either too large to scan or not meaningful
# as a discrete domain.
SKIP_TYPES = {
    "text", "ntext",
    "varbinary", "binary", "image",
    "xml", "geography", "geometry",
    "hierarchyid", "sql_variant",
    "timestamp", "rowversion",
}

# (max) lengths are reported as -1 by SQL Server for nvarchar(max) etc.; we
# also want to skip those.
MAX_LEN_SKIP = -1


# ─────────────────────────────────────────
# Phase A: schema metadata
# Same SQL as dump_corral_schema.py.
# ─────────────────────────────────────────

TABLES_SQL = """
SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE
FROM INFORMATION_SCHEMA.TABLES
WHERE TABLE_SCHEMA NOT IN ('sys','INFORMATION_SCHEMA')
ORDER BY TABLE_SCHEMA, TABLE_NAME
"""

COLUMNS_SQL = """
SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, ORDINAL_POSITION,
       DATA_TYPE, CHARACTER_MAXIMUM_LENGTH, IS_NULLABLE
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA NOT IN ('sys','INFORMATION_SCHEMA')
ORDER BY TABLE_SCHEMA, TABLE_NAME, ORDINAL_POSITION
"""

PK_SQL = """
SELECT kcu.TABLE_SCHEMA, kcu.TABLE_NAME, kcu.COLUMN_NAME
FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
  ON tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
 AND tc.TABLE_SCHEMA   = kcu.TABLE_SCHEMA
WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
"""

FK_SQL = """
SELECT
    fk.name                AS fk_name,
    sch_p.name             AS parent_schema,
    tp.name                AS parent_table,
    cp.name                AS parent_column,
    sch_r.name             AS ref_schema,
    tr.name                AS ref_table,
    cr.name                AS ref_column
FROM sys.foreign_keys fk
JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
JOIN sys.tables   tp     ON fkc.parent_object_id      = tp.object_id
JOIN sys.schemas  sch_p  ON tp.schema_id              = sch_p.schema_id
JOIN sys.columns  cp     ON fkc.parent_object_id      = cp.object_id
                         AND fkc.parent_column_id     = cp.column_id
JOIN sys.tables   tr     ON fkc.referenced_object_id  = tr.object_id
JOIN sys.schemas  sch_r  ON tr.schema_id              = sch_r.schema_id
JOIN sys.columns  cr     ON fkc.referenced_object_id  = cr.object_id
                         AND fkc.referenced_column_id = cr.column_id
ORDER BY fk_name, fkc.constraint_column_id
"""

ROWCOUNT_SQL = """
SELECT s.name AS schema_name, t.name AS table_name, SUM(p.rows) AS row_count
FROM sys.tables t
JOIN sys.schemas s ON t.schema_id = s.schema_id
JOIN sys.partitions p ON p.object_id = t.object_id AND p.index_id IN (0,1)
GROUP BY s.name, t.name
"""


def fetch_metadata(conn) -> dict:
    """Phase A: return the schema skeleton + foreign keys."""
    tables = [dict(r._mapping) for r in conn.execute(text(TABLES_SQL))]
    columns = [dict(r._mapping) for r in conn.execute(text(COLUMNS_SQL))]
    pks = [dict(r._mapping) for r in conn.execute(text(PK_SQL))]
    fks = [dict(r._mapping) for r in conn.execute(text(FK_SQL))]
    rowcounts = {
        (r.schema_name, r.table_name): int(r.row_count or 0)
        for r in conn.execute(text(ROWCOUNT_SQL))
    }

    cols_by_tbl: dict[tuple, list] = defaultdict(list)
    for c in columns:
        cols_by_tbl[(c["TABLE_SCHEMA"], c["TABLE_NAME"])].append(
            {
                "name": c["COLUMN_NAME"],
                "ordinal": c["ORDINAL_POSITION"],
                "type": c["DATA_TYPE"],
                "max_len": c["CHARACTER_MAXIMUM_LENGTH"],
                "nullable": c["IS_NULLABLE"] == "YES",
            }
        )

    pk_by_tbl: dict[tuple, list] = defaultdict(list)
    for p in pks:
        pk_by_tbl[(p["TABLE_SCHEMA"], p["TABLE_NAME"])].append(p["COLUMN_NAME"])

    fk_list = [
        {
            "name": f["fk_name"],
            "parent": f"{f['parent_schema']}.{f['parent_table']}",
            "parent_column": f["parent_column"],
            "ref": f"{f['ref_schema']}.{f['ref_table']}",
            "ref_column": f["ref_column"],
        }
        for f in fks
    ]

    tables_out = []
    for t in tables:
        if t["TABLE_SCHEMA"] in SKIP_SCHEMAS:
            continue
        key = (t["TABLE_SCHEMA"], t["TABLE_NAME"])
        tables_out.append(
            {
                "schema": t["TABLE_SCHEMA"],
                "name": t["TABLE_NAME"],
                "type": t["TABLE_TYPE"],
                "row_count": rowcounts.get(key),
                "columns": cols_by_tbl.get(key, []),
                "primary_key": pk_by_tbl.get(key, []),
            }
        )

    return {"tables": tables_out, "foreign_keys": fk_list}


# ─────────────────────────────────────────
# Phase B: domain-value profiling
# ─────────────────────────────────────────


def _jsonable(v):
    """Coerce SQL values to JSON-serialisable Python types."""
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        # Prefer int if it's exact, else float.
        if v == v.to_integral_value():
            return int(v)
        return float(v)
    if isinstance(v, (bytes, bytearray)):
        return f"<binary {len(v)}B>"
    return v


def _qname(schema: str, name: str) -> str:
    """SQL Server quoted identifier - escape any embedded ']' by doubling."""
    s = schema.replace("]", "]]")
    n = name.replace("]", "]]")
    return f"[{s}].[{n}]"


def _quote_col(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


def column_skippable(col: dict) -> str | None:
    """Return a `domain_status` reason if the column should be skipped from
    domain profiling, else None."""
    t = (col.get("type") or "").lower()
    if t in SKIP_TYPES:
        return f"skipped_type_{t}"
    if col.get("max_len") == MAX_LEN_SKIP and t in (
        "varchar", "nvarchar", "char", "nchar", "varbinary",
    ):
        return "skipped_max_length"
    return None


def profile_column(
    conn,
    schema: str,
    table: str,
    column: str,
    row_count: int | None,
    cardinality_cap: int,
    row_sample_threshold: int,
    row_sample_size: int,
) -> dict:
    """Probe one column's distinct cardinality + values where feasible.

    Returns a dict with `distinct_count`, `domain_status`, and (when
    appropriate) `domain_values: [{value, count}, ...]`.
    """
    qtab = _qname(schema, table)
    qcol = _quote_col(column)

    # Big tables get sampled. SQL Server's TABLESAMPLE has selectivity
    # quirks, so we use a deterministic TOP via a derived table.
    if row_count and row_count > row_sample_threshold:
        sample_src = (
            f"(SELECT TOP {row_sample_size} {qcol} "
            f"FROM {qtab} WITH (NOLOCK)) AS _s"
        )
        sample_marker = f"sampled_{row_sample_size}"
    else:
        sample_src = f"{qtab} WITH (NOLOCK)"
        sample_marker = "complete"

    # GROUP BY with TOP (cap+1) - SQL Server bails after cap+1 distinct
    # values, so this is cheap even on big tables.
    sql = (
        f"SELECT TOP {cardinality_cap + 1} {qcol} AS v, "
        f"COUNT_BIG(*) AS c "
        f"FROM {sample_src} "
        f"GROUP BY {qcol} "
        f"ORDER BY COUNT_BIG(*) DESC"
    )
    rows = list(conn.execute(text(sql)))

    if len(rows) > cardinality_cap:
        # Distinct values exceed the cap - report cardinality only.
        return {
            "distinct_count": None,
            "domain_status": (
                "high_cardinality_in_sample"
                if sample_marker.startswith("sampled_")
                else "high_cardinality"
            ),
        }

    return {
        "distinct_count": len(rows),
        "domain_status": sample_marker,
        "domain_values": [
            {"value": _jsonable(r.v), "count": int(r.c)} for r in rows
        ],
    }


def profile_table(
    conn,
    table: dict,
    cardinality_cap: int,
    row_sample_threshold: int,
    row_sample_size: int,
) -> None:
    """Mutates `table` in place - adds domain fields to each column."""
    schema = table["schema"]
    name = table["name"]
    row_count = table.get("row_count")

    for col in table["columns"]:
        skip_reason = column_skippable(col)
        if skip_reason:
            col["domain_status"] = skip_reason
            continue
        try:
            result = profile_column(
                conn, schema, name, col["name"], row_count,
                cardinality_cap, row_sample_threshold, row_sample_size,
            )
            col.update(result)
        except SQLAlchemyError as e:
            # Don't let one bad column nuke the whole table.
            col["domain_status"] = "error"
            col["domain_error"] = str(e.orig if hasattr(e, "orig") else e)[:200]


# ─────────────────────────────────────────
# I/O: incremental save + resume
# ─────────────────────────────────────────


def save_partial(payload: dict) -> None:
    PARTIAL_JSON.write_text(
        json.dumps(payload, indent=2, default=str), encoding="utf-8"
    )


def load_partial() -> dict | None:
    if PARTIAL_JSON.exists():
        try:
            return json.loads(PARTIAL_JSON.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
    return None


def table_was_profiled(table: dict) -> bool:
    """A table is considered profiled if every non-skipped column has a
    domain_status field. Cheap heuristic for resume detection."""
    if not table.get("columns"):
        return True
    for col in table["columns"]:
        if "domain_status" not in col:
            return False
    return True


# ─────────────────────────────────────────
# Main
# ─────────────────────────────────────────


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--skip-domains", action="store_true",
        help="Phase A only (metadata + row counts). Fast.",
    )
    p.add_argument(
        "--schemas", default="",
        help="Comma-separated schema filter (e.g. dbo,accela). Default: all "
             "non-system schemas.",
    )
    p.add_argument(
        "--cardinality-cap", type=int, default=100,
        help="Max distinct values to enumerate per column (default: 100).",
    )
    p.add_argument(
        "--row-sample-threshold", type=int, default=500_000,
        help="Sample tables above this row count (default: 500,000).",
    )
    p.add_argument(
        "--row-sample-size", type=int, default=100_000,
        help="Sample size for big tables (default: 100,000).",
    )
    p.add_argument(
        "--limit-tables", type=int, default=0,
        help="Stop after N tables in Phase B (0 = no limit). Useful for "
             "smoke tests.",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    schema_filter = {s.strip() for s in args.schemas.split(",") if s.strip()}

    print("=== Phase A: schema metadata ===")
    t0 = time.time()
    engine = get_engine()
    with engine.connect() as conn:
        payload = fetch_metadata(conn)
    elapsed = time.time() - t0
    n_tables_total = len(payload["tables"])
    n_fks = len(payload["foreign_keys"])
    print(f"Found {n_tables_total} tables/views and {n_fks} foreign keys "
          f"({elapsed:.1f}s).")

    # Apply schema filter if requested.
    if schema_filter:
        payload["tables"] = [
            t for t in payload["tables"] if t["schema"] in schema_filter
        ]
        print(f"Filtered to {len(payload['tables'])} tables in schemas: "
              f"{sorted(schema_filter)}")

    if args.skip_domains:
        OUT_JSON.write_text(
            json.dumps(payload, indent=2, default=str), encoding="utf-8"
        )
        print(f"Wrote {OUT_JSON} (metadata only).")
        return

    # Phase B: resume if there's a partial file.
    prior = load_partial()
    if prior and prior.get("tables"):
        prior_idx = {(t["schema"], t["name"]): t for t in prior["tables"]}
        n_resumed = 0
        for t in payload["tables"]:
            key = (t["schema"], t["name"])
            if key in prior_idx and table_was_profiled(prior_idx[key]):
                t["columns"] = prior_idx[key]["columns"]
                n_resumed += 1
        if n_resumed:
            print(f"Resuming - {n_resumed} tables already profiled from "
                  f"{PARTIAL_JSON.name}.")

    print("\n=== Phase B: domain-value profiling ===")
    print(f"  cardinality cap: {args.cardinality_cap}")
    print(f"  row-sample threshold: {args.row_sample_threshold:,}")
    print(f"  row-sample size: {args.row_sample_size:,}")
    print()

    profiled = 0
    skipped = 0
    pending = [t for t in payload["tables"] if not table_was_profiled(t)]
    total = len(pending)
    print(f"{total} tables to profile (of {len(payload['tables'])} total).\n")

    with engine.connect() as conn:
        for i, t in enumerate(pending, 1):
            if args.limit_tables and profiled >= args.limit_tables:
                print(f"  hit --limit-tables {args.limit_tables}; stopping.")
                break
            qname = f"{t['schema']}.{t['name']}"
            t_start = time.time()
            try:
                profile_table(
                    conn, t,
                    args.cardinality_cap,
                    args.row_sample_threshold,
                    args.row_sample_size,
                )
                profiled += 1
            except SQLAlchemyError as e:
                msg = str(e.orig if hasattr(e, "orig") else e)[:160]
                # Mark every still-unprofiled column as errored so resume
                # doesn't loop on this table forever.
                for col in t["columns"]:
                    col.setdefault("domain_status", "error_table")
                    col.setdefault("domain_error", msg)
                skipped += 1
            ncols = len(t["columns"])
            done = sum(1 for c in t["columns"] if "domain_status" in c)
            elapsed = time.time() - t_start
            rc = t.get("row_count")
            rc_str = f"{rc:,}" if rc is not None else "?"
            print(
                f"[{i:>4}/{total}] {qname:<60s} "
                f"rows={rc_str:>12s}  cols={done}/{ncols}  "
                f"{elapsed:>5.1f}s"
            )
            save_partial(payload)

    OUT_JSON.write_text(
        json.dumps(payload, indent=2, default=str), encoding="utf-8"
    )
    if PARTIAL_JSON.exists():
        PARTIAL_JSON.unlink()

    print()
    print(f"Wrote {OUT_JSON}")
    print(f"Tables profiled: {profiled}  errored: {skipped}  "
          f"total in JSON: {len(payload['tables'])}  FKs: {n_fks}")


if __name__ == "__main__":
    main()
