"""Find the residential unit(s) present in an analyst "FinalRES" workbook but
missing from the Parcel Development History (PDH) feature class.

Per-year totals are a clean comparison, but a raw per-APN diff is swamped: the
ETL's genealogy remaps (split/merge/rename, sometimes A->B->A cycles) and the
spatial crosswalk move thousands of units onto different APNs in the FC vs the
raw analyst table. They net out, but drown the one real difference.

Robust fix: union-find every genealogy edge (apn_old <-> apn_new) into connected
components, then map BOTH the analyst APNs and the FC APNs to their component
representative before diffing. Every remap stays inside one component, so all
the moves cancel regardless of direction, chaining, or the ETL's conflict-skip
- and only a genuinely dropped unit survives as a non-zero cell.

Usage:
    python parcel_development_history_etl/scripts/reconcile_finalres_vs_pdh.py
    python parcel_development_history_etl/scripts/reconcile_finalres_vs_pdh.py "path/to/FinalRES.xlsx"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from config import OUTPUT_FC, FC_APN, FC_YEAR, FC_UNITS, FC_COUNTY, GENEALOGY_TAHOE
from utils import canonical_apn

DEFAULT_XLSX = (
    Path(__file__).resolve().parents[2]
    / "data" / "raw_data" / "Copy of FinalRES.xlsx"
)


def load_wide(path):
    """Wide APN x 'YYYY Final' table -> long (canonical apn, year, units)."""
    path = str(path)
    df = pd.read_excel(path) if path.lower().endswith((".xlsx", ".xls")) else pd.read_csv(path)
    apn_col = next(c for c in df.columns if str(c).strip().upper() == "APN")
    year_cols = {c: int(str(c)[:4]) for c in df.columns if "Final" in str(c)}
    df["_apn"] = df[apn_col].map(canonical_apn)
    long = df[["_apn", *year_cols]].melt(id_vars="_apn", var_name="col", value_name="units")
    long["year"] = long["col"].map(year_cols)
    long["units"] = pd.to_numeric(long["units"], errors="coerce").fillna(0)
    long = long[long["_apn"].notna()]
    return long.groupby(["_apn", "year"], as_index=False)["units"].sum()


def load_fc():
    """PDH FC -> long (canonical apn, year, units)."""
    import arcpy
    rows = []
    with arcpy.da.SearchCursor(OUTPUT_FC, [FC_APN, FC_YEAR, FC_UNITS]) as cur:
        for apn, year, units in cur:
            rows.append((canonical_apn(apn), year, units))
    df = pd.DataFrame(rows, columns=["_apn", "year", "units"])
    df = df[df["_apn"].notna()]
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df["units"] = pd.to_numeric(df["units"], errors="coerce").fillna(0)
    return df.groupby(["_apn", "year"], as_index=False)["units"].sum()


def genealogy_rep():
    """Union-find over apn_old<->apn_new edges. Returns apn -> component rep."""
    g = pd.read_csv(GENEALOGY_TAHOE, dtype=str)
    g.columns = g.columns.str.strip()
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        root = x
        while parent[root] != root:
            root = parent[root]
        while parent[x] != root:       # path compression
            parent[x], x = root, parent[x]
        return root

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)   # deterministic rep

    for a, b in zip(g["apn_old"].map(canonical_apn), g["apn_new"].map(canonical_apn)):
        if a and b:
            union(a, b)
    return {x: find(x) for x in list(parent)}


def main():
    xlsx = sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT_XLSX)
    print(f"Analyst : {xlsx}")
    print(f"PDH FC  : {OUTPUT_FC}\n")

    analyst = load_wide(xlsx).rename(columns={"units": "analyst"})
    fc = load_fc().rename(columns={"units": "fc"})

    # ---- per-year totals -------------------------------------------------
    totals = (analyst.groupby("year")["analyst"].sum().to_frame()
              .join(fc.groupby("year")["fc"].sum().to_frame(), how="outer")
              .fillna(0).astype(int))
    totals["diff"] = totals["analyst"] - totals["fc"]
    print("Per-year totals (analyst vs PDH FC):")
    print(totals.to_string())
    short_years = totals.index[totals["diff"] != 0].tolist()
    print(f"\nYears differing: {short_years or 'none'}\n")
    if not short_years:
        return

    # ---- collapse genealogy components, then diff ------------------------
    rep = genealogy_rep()
    analyst["grp"] = analyst["_apn"].map(lambda a: rep.get(a, a))
    fc["grp"] = fc["_apn"].map(lambda a: rep.get(a, a))

    a = analyst.groupby(["grp", "year"], as_index=False)["analyst"].sum()
    f = fc.groupby(["grp", "year"], as_index=False)["fc"].sum()
    m = a.merge(f, on=["grp", "year"], how="outer")
    m[["analyst", "fc"]] = m[["analyst", "fc"]].fillna(0)
    m["diff"] = m["analyst"] - m["fc"]

    hits = (m[(m["diff"] != 0) & (m["year"].isin(short_years))]
            .groupby("grp")
            .agg(net=("diff", "sum"),
                 years=("year", lambda s: ",".join(map(str, sorted(int(y) for y in s)))))
            .reset_index().sort_values("net", ascending=False))
    print(f"Genealogy-collapsed mismatches in short years: {len(hits)} component(s)")
    print(hits.to_string(index=False))

    # ---- show the APNs inside each analyst-surplus component -------------
    for _, h in hits[hits["net"] > 0].iterrows():
        grp = h["grp"]
        apns = sorted(set(analyst.loc[analyst["grp"] == grp, "_apn"])
                      | set(fc.loc[fc["grp"] == grp, "_apn"]))
        print(f"\n=== component '{grp}'  net +{int(h['net'])}  years {h['years']} ===")
        for apn in apns:
            ana = analyst[(analyst["_apn"] == apn)].set_index("year")["analyst"]
            fcc = fc[(fc["_apn"] == apn)].set_index("year")["fc"]
            in_fc = "in FC" if not fcc.empty else "NOT in FC"
            yrs = ",".join(f"{y}:{int(ana.get(y,0))}/{int(fcc.get(y,0))}"
                           for y in short_years)
            print(f"  APN {apn} ({in_fc})  analyst/fc by year -> {yrs}")


if __name__ == "__main__":
    main()
