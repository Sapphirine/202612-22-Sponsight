"""Step 06c: check that the Spark panel (data/panel.parquet) equals the pandas reference (data/panel_pandas.parquet).
Exit code 1 if the keys or any of the 9 numeric columns differ. Employer name spelling and NAICS are not compared:
ties for the most common spelling and 'first row' are arbitrary, and neither column is used downstream."""
import sys, pandas as pd
a = pd.read_parquet("data/panel_pandas.parquet"); b = pd.read_parquet("data/panel.parquet")
m = a.merge(b, on=["fein", "FY"], how="outer", suffixes=("_pd", "_sp"), indicator=True)
bad = int((m._merge != "both").sum()); both = m[m._merge == "both"]
print("keys: both", len(both), "| only pandas", int((m._merge == "left_only").sum()), "| only spark", int((m._merge == "right_only").sum()))
for c in ["n", "workers", "new", "cont", "lvl_low", "lvl_known", "soft", "dep", "states"]:
    k = int(((both[c + "_pd"].astype(float) - both[c + "_sp"].astype(float)).abs() > 1e-9).sum()); bad += k
    print(f"  {c:10s} mismatching rows: {k}")
print("IDENTICAL" if bad == 0 else f"MISMATCH ({bad})"); sys.exit(1 if bad else 0)
