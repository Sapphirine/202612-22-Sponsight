"""Reference implementation in pandas of the employer-year panel (the main path is Spark: 06a + 06b).
Kept for verification (06c) and the speed comparison (06d). Output: data/panel_pandas.parquet"""
import glob, pandas as pd, numpy as np
df = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob("data/parq/*.parquet"))], ignore_index=True)
df["decision"] = pd.to_datetime(df.DECISION_DATE, errors="coerce").fillna(pd.to_datetime(df.RECEIVED_DATE, errors="coerce"))
df["FY"] = df.decision.dt.year + (df.decision.dt.month >= 10).astype(int)
df = df[df.FY.between(2022, 2026)].copy()
# FEIN is blank in the FY2022-23 files, so the employer key is the normalized employer name (suffixes stripped)
SUF = r"\b(inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|limited|lp|llp|plc|pc|pllc)\b"
nm = df.EMPLOYER_NAME.astype(str).str.lower().str.replace(r"[^a-z0-9 ]", " ", regex=True).str.replace(SUF, " ", regex=True)
df["fein"] = nm.str.replace(r"\s+", " ", regex=True).str.strip()      # column name kept for downstream code: 'fein' = employer key
df["cert"] = df.CASE_STATUS.astype(str).str.startswith("Certified")
df = df[df.cert]                                   # certified LCAs only
w = df.TOTAL_WORKER_POSITIONS.fillna(1).clip(1, 200)
df["workers"] = w
df["new"] = (df.NEW_EMPLOYMENT.fillna(0) > 0).astype(int)
df["cont"] = (df.CONTINUED_EMPLOYMENT.fillna(0) > 0).astype(int)
lvl = df.PW_WAGE_LEVEL.astype(str).str.upper().str.strip()
df["lvl_low"] = lvl.isin(["I", "II"]).astype(int); df["lvl_known"] = lvl.isin(["I","II","III","IV"]).astype(int)
df["soft"] = df.SOC_CODE.astype(str).str.startswith(("15-", "17-")).astype(int)   # computer/math + engineering occupations
df["dep"] = (df.H_1B_DEPENDENT.astype(str).str.upper().str.startswith("Y")).astype(int)
g = df.groupby(["fein", "FY"])
panel = g.agg(n=("CASE_NUMBER", "size"), workers=("workers", "sum"), new=("new", "sum"), cont=("cont", "sum"),
              lvl_low=("lvl_low", "sum"), lvl_known=("lvl_known", "sum"), soft=("soft", "sum"), dep=("dep", "max"),
              states=("WORKSITE_STATE", "nunique"), name=("EMPLOYER_NAME", lambda s: s.value_counts().index[0]),
              naics=("NAICS_CODE", lambda s: str(s.iloc[0])[:2])).reset_index()
panel.to_parquet("data/panel_pandas.parquet", index=False)
print(panel.shape, panel.fein.nunique()); print(panel.groupby("FY").agg(employers=("fein", "nunique"), lca=("n", "sum")))
