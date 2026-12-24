"""
export_sde_for_analyst.py - snapshot the SDE cumulative accounting source
tables to CSV so the analyst can review and edit them outside SDE.

Tables exported (paths in config.py):
    SDE.Tahoe_APN_Genealogy          (Tabular) - consolidated APN genealogy
    SDE.Parcel_APN_NewOld            (Tabular) - new / retired APN discoveries
    SDE.Development_Right_*          (Tabular) - every table with that prefix,
                                               discovered at run time
    SDE.Parcel_Development_History   (Vector)  - per-parcel, per-year history,
                                               read from the named version in
                                               SDE_PARCEL_HISTORY_VERSION when set

Rules:
    - Every attribute field is exported, including OBJECTID (and GlobalID
      where present). Those are the keys for applying edits back to SDE, so
      the analyst must leave them untouched.
    - Geometry and geometry-derived fields are dropped; the output is a plain
      table, not a feature class.
    - Nulls are written as empty cells. Dates are ISO (YYYY-MM-DD HH:MM:SS).
    - Files are UTF-8 with a BOM so Excel opens them cleanly.
    - A table with more rows than Excel can open (EXCEL_MAX_ROWS) is split
      into one CSV per YEAR instead of one file.

Why SQL instead of an arcpy cursor: most of these tables carry nvarchar(max)
text columns. arcpy.da.SearchCursor fetches each of those values in its own
round trip (about four rows per second on the genealogy table). Reading
through arcpy.ArcSDESQLExecute with the text cast to nvarchar(4000) is set
based and takes minutes. The script checks MAX(LEN()) first and refuses to
export a table where the cast would truncate anything.

Usage:
    PYTHONIOENCODING=utf-8 \\
      "C:/Program Files/ArcGIS/Pro/bin/Python/envs/arcgispro-py3/python.exe" \\
      parcel_development_history_etl/scripts/export_sde_for_analyst.py

    Add --only <text> to export just the tables whose name contains <text>
    (for example --only Development_Right). Other files in today's folder
    and their manifest rows are left as they are.

Output:
    data/processed_data/sde_export_YYYYMMDD/
        Tahoe_APN_Genealogy.csv
        Parcel_APN_NewOld.csv
        Development_Right_<name>.csv   (one per table)
        Parcel_Development_History.csv   (or Parcel_Development_History_by_year/
                                         one CSV per YEAR, once it passes
                                         EXCEL_MAX_ROWS)
        _manifest.csv     (source, version, row counts, export time)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import sys
from pathlib import Path

# Repo-relative import: make `from config import ...` resolve from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import arcpy  # noqa: E402

from config import (  # noqa: E402
    ANALYST_EXPORT_ROOT,
    EXCEL_MAX_ROWS,
    FC_YEAR,
    SDE_DEVELOPMENT_RIGHT_PREFIX,
    SDE_PARCEL_APN_NEWOLD,
    SDE_PARCEL_DEVELOPMENT_HISTORY,
    SDE_PARCEL_HISTORY_VERSION,
    SDE_TABULAR,
    SDE_TAHOE_APN_GENEALOGY,
)
from utils import get_logger  # noqa: E402

log = get_logger("export_sde_for_analyst")

SKIP_FIELD_TYPES = {"Geometry", "Blob", "Raster"}
ENCODING = "utf-8-sig"       # BOM so Excel detects UTF-8
TEXT_CAST_LEN = 4000         # nvarchar(max) columns are cast to this length
MANIFEST_HEADER = ["file", "sde_source", "sde_version", "rows", "fields", "exported_at"]


# ── Table list ────────────────────────────────────────────────────────────────

def development_right_tables() -> list[tuple[str, str, str]]:
    """Every Tabular table whose name starts with SDE_DEVELOPMENT_RIGHT_PREFIX."""
    arcpy.env.workspace = SDE_TABULAR
    found = {}
    for qualified in arcpy.ListTables(f"*{SDE_DEVELOPMENT_RIGHT_PREFIX}*") or []:
        parts = qualified.split(".")
        name, owner = parts[-1], parts[-2] if len(parts) > 1 else "SDE"
        if name.startswith(SDE_DEVELOPMENT_RIGHT_PREFIX):
            found[name] = f"{SDE_TABULAR}\\{owner}.{name}"   # dedupe db-qualified repeats
    return [(name, found[name], "") for name in sorted(found)]


def table_list() -> list[tuple[str, str, str]]:
    """(output name, SDE path, named version or ""). Small tables first so a
    failure on the large feature class does not cost the quick ones."""
    return (
        [("Tahoe_APN_Genealogy", SDE_TAHOE_APN_GENEALOGY, ""),
         ("Parcel_APN_NewOld", SDE_PARCEL_APN_NEWOLD, "")]
        + development_right_tables()
        + [("Parcel_Development_History", SDE_PARCEL_DEVELOPMENT_HISTORY, SDE_PARCEL_HISTORY_VERSION)]
    )


# ── SQL helpers ───────────────────────────────────────────────────────────────

def sde_file(source: str) -> str:
    """The .sde connection file portion of a dataset path."""
    return source[: source.lower().index(".sde") + 4]


def query(conn, sql: str) -> list[list]:
    """Run a SELECT and always return a list of rows.

    ArcSDESQLExecute returns True for an empty result and a bare scalar for a
    one-row, one-column result; normalize both.
    """
    res = conn.execute(sql)
    if res is True or res is None:
        return []
    if not isinstance(res, list):
        return [[res]]
    return res


def select_expression(field) -> str:
    """SQL expression that returns one field in a CSV-ready form."""
    col = f"[{field.name}]"
    if field.type == "String" and (field.length == 0 or field.length > TEXT_CAST_LEN):
        return f"CAST({col} AS nvarchar({TEXT_CAST_LEN}))"
    if field.type == "Date":
        return f"CONVERT(varchar(19), {col}, 120)"       # YYYY-MM-DD HH:MM:SS
    if field.type == "DateOnly":
        return f"CONVERT(varchar(10), {col}, 23)"        # YYYY-MM-DD
    if field.type in ("TimeOnly", "TimestampOffset"):
        return f"CAST({col} AS varchar(40))"
    if field.type in ("GlobalID", "Guid"):
        return f"'{{' + CAST({col} AS varchar(36)) + '}}'"   # {GUID}, as ArcGIS shows it
    return col


def fmt(value):
    """Format one cell for CSV."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return int(value)          # 2018.0 -> 2018 (Double fields holding whole numbers)
    return value


def write_csv(path: Path, header: list[str], rows: list[list]) -> int:
    with open(path, "w", newline="", encoding=ENCODING) as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows([fmt(v) for v in row] for row in rows)
    return len(rows)


# ── Export one table ──────────────────────────────────────────────────────────

def export_table(name: str, source: str, named_version: str, out_root: Path) -> tuple[list, bool]:
    """Export one SDE table. Returns (manifest rows, ok)."""
    if not arcpy.Exists(source):
        log.error("%s not found: %s", name, source)
        return [], False

    fields = [
        f for f in arcpy.ListFields(source)
        if f.type not in SKIP_FIELD_TYPES and not f.name.lower().startswith("shape")
    ]
    header = [f.name for f in fields]
    select_list = ", ".join(select_expression(f) for f in fields)

    # Versioned data is read through the versioned view (<table>_evw), which
    # shows DEFAULT unless the session is pointed at a named version.
    conn = arcpy.ArcSDESQLExecute(sde_file(source))
    sql_table = Path(source).name
    version = ""
    if arcpy.Describe(source).isVersioned:
        sql_table += "_evw"
        version = named_version or "sde.DEFAULT"
        if named_version:
            conn.execute(f"EXEC sde.set_current_version '{named_version}'")

    expected = int(query(conn, f"SELECT COUNT(*) FROM {sql_table}")[0][0])
    log.info("%s: %s rows, %d fields, version '%s'", name, f"{expected:,}", len(fields), version)

    # Refuse to truncate: every cast text column must fit in TEXT_CAST_LEN.
    cast_cols = [f.name for f in fields if select_expression(f).startswith("CAST(") and f.type == "String"]
    if cast_cols and expected:
        lens = query(conn, "SELECT " + ", ".join(f"MAX(LEN([{c}]))" for c in cast_cols) + f" FROM {sql_table}")[0]
        too_long = [c for c, n in zip(cast_cols, lens) if n is not None and n > TEXT_CAST_LEN]
        if too_long:
            log.error("%s: text longer than %d characters in %s; not exported",
                      name, TEXT_CAST_LEN, too_long)
            return [], False

    oid = next((f.name for f in fields if f.type == "OID"), header[0])
    exported_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    manifest = []

    if expected + 1 > EXCEL_MAX_ROWS and FC_YEAR in header:
        log.info("%s exceeds the Excel row limit (%s); splitting by %s",
                 name, f"{EXCEL_MAX_ROWS:,}", FC_YEAR)
        sub = out_root / f"{name}_by_year"
        sub.mkdir(parents=True, exist_ok=True)
        years = [r[0] for r in query(
            conn, f"SELECT [{FC_YEAR}] FROM {sql_table} GROUP BY [{FC_YEAR}] ORDER BY [{FC_YEAR}]")]
        written = 0
        for year in years:
            label = "null_year" if year is None else str(int(year))
            where = f"[{FC_YEAR}] IS NULL" if year is None else f"[{FC_YEAR}] = {int(year)}"
            rows = query(conn, f"SELECT {select_list} FROM {sql_table} WHERE {where} ORDER BY [{oid}]")
            n = write_csv(sub / f"{name}_{label}.csv", header, rows)
            written += n
            manifest.append([f"{sub.name}/{name}_{label}.csv", source, version, n, len(fields), exported_at])
            log.info("  %s: %s rows", label, f"{n:,}")
    else:
        rows = query(conn, f"SELECT {select_list} FROM {sql_table} ORDER BY [{oid}]")
        written = write_csv(out_root / f"{name}.csv", header, rows)
        manifest.append([f"{name}.csv", source, version, written, len(fields), exported_at])

    if written != expected:
        log.error("%s: wrote %s rows but SDE count is %s", name, f"{written:,}", f"{expected:,}")
        return manifest, False
    log.info("%s: wrote %s rows (matches SDE count)", name, f"{written:,}")
    return manifest, True


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--only", default="",
                        help="export only tables whose name contains this text (case-insensitive)")
    args = parser.parse_args()

    stamp = dt.date.today().strftime("%Y%m%d")
    out_root = Path(ANALYST_EXPORT_ROOT) / f"sde_export_{stamp}"
    out_root.mkdir(parents=True, exist_ok=True)
    log.info("Export folder: %s", out_root)

    tables = [t for t in table_list() if args.only.lower() in t[0].lower()]
    if not tables:
        log.error("no tables match --only %s", args.only)
        return 1
    log.info("Exporting %d tables: %s", len(tables), ", ".join(t[0] for t in tables))

    manifest, failed = [], False
    for name, source, named_version in tables:
        try:
            rows, ok = export_table(name, source, named_version, out_root)
        except Exception:
            log.exception("%s: export failed", name)
            rows, ok = [], False
        manifest.extend(rows)
        failed = failed or not ok

    # Keep manifest rows from an earlier run today for files this run did not rewrite.
    manifest_path = out_root / "_manifest.csv"
    rewritten = {row[0] for row in manifest}
    if manifest_path.exists():
        with open(manifest_path, newline="", encoding=ENCODING) as f:
            kept = [r for r in list(csv.reader(f))[1:] if r and r[0] not in rewritten]
        manifest = kept + manifest
    with open(manifest_path, "w", newline="", encoding=ENCODING) as f:
        w = csv.writer(f)
        w.writerow(MANIFEST_HEADER)
        w.writerows(manifest)
    log.info("Manifest: %s (%d files)", manifest_path, len(manifest))

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
