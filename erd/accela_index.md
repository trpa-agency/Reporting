# Accela Database Inventory

Dumped 2026-06-08. 1 schemas · 1,258 tables · 26,159,528 total rows.

## Schemas

| Schema | Tables | Views | Rows | Page |
|---|---:|---:|---:|---|
| `dbo` | 1,009 | 249 | 26,159,528 | [accela_dbo.md](accela_dbo.md) |

## How this was built

- Schema dump: `python erd/dump_accela_schema.py`
- Domain values are enumerated for any column with ≤ 100 distinct values; tables over 500,000 rows were sampled from the first 100,000 rows. See the `Domain` column on each table page for per-column status (a `(100k sample)` tag is added where sampling applied).
- ERD pages: `python erd/build_accela_erd.py`
- HTML siblings: `python erd/build_md_pages.py`
